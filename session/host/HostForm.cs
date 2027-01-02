using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;
using Microsoft.Win32;

namespace SilverPalace.SessionHost;

/// <summary>
/// 子会话宿主窗口：进程内嵌 Microsoft RDP ActiveX 控件（MsTscAx，即 mstsc 的内核）。
///   - 用系统「子会话」能力（WTSEnableChildSessions + ConnectToChildSession）：连的是绑定在当前登录会话上的
///     本机环回子会话，用的是当前 Windows 账户（同一份用户目录，无需新建账户、无需密码、无需改 termsrv）。
///   - 隐藏态：窗口挪到屏幕外、Opacity=0、不进任务栏 —— 连接由本进程维持；
///   - 预览态：把同一个窗口挪回屏幕显示（原生 RDP 渲染，流畅），只读时禁用 RDP 控件锁住键鼠。
/// 参考 AzurPromilia-AutoPilot 的 RdpHostForm / 子会话宿主做法。控制口：127.0.0.1:47322（文本命令）。
/// </summary>
internal sealed class HostForm : Form
{
    private const int ToolbarHeight = 36;
    private const int StatusHeight = 26;

    private readonly HostOptions _opt;
    private readonly Panel _hostPanel;
    private readonly TableLayoutPanel _toolbarPanel;
    private readonly FlowLayoutPanel _flow;
    private readonly Label _modeLabel;
    private readonly Label _statusLabel;
    private readonly Button _readonlyButton;
    private readonly Button _topMostButton;
    private readonly Button _hideButton;
    private readonly System.Windows.Forms.Timer _timer;

    private HostServer? _server;
    private RdpAx? _control;
    private ITaskbarList? _taskbar;

    private bool _preview;
    private bool _readOnly;
    private volatile bool _wantConnected;
    private volatile bool _connecting;
    private volatile bool _connected;
    private volatile bool _rdpDropped;
    private volatile int _childSid;
    private volatile bool _envReady;
    private EnvironmentResult? _env;
    private bool _loginComplete;
    private DateTime _loginAt = DateTime.MinValue;
    private bool _exiting;
    private int _connectAttempts;
    private DateTime _attemptAt = DateTime.MinValue;
    private DateTime _nextConnectAt = DateTime.MinValue;
    private Rectangle _previewBounds;
    private int _sweepsLeft;
    private DateTime _nextSweepAt = DateTime.MinValue;
    private int _ownedSid; // 已记住（登录时间戳）的子会话号；注销确认前不清零，便于重试

    // RDP 控件事件委托（必须保住引用，防止被 GC）
    private Action? _evConnected;
    private Action? _evLogin;
    private Action<int>? _evDisconnected;
    private Action<int>? _evFatal;
    private Action<int>? _evLogonError;

    internal HostForm(HostOptions opt)
    {
        _opt = opt;
        _readOnly = opt.ReadOnly;
        TopMost = opt.TopMost;

        AutoScaleMode = AutoScaleMode.None;
        StartPosition = FormStartPosition.Manual;
        FormBorderStyle = FormBorderStyle.Sizable;
        ShowInTaskbar = false;
        Opacity = 0;
        BackColor = Color.FromArgb(24, 34, 42);
        MinimumSize = new Size(480, 320);

        // 默认预览位置：主屏右上角，画面区 16:9
        var wa = (Screen.PrimaryScreen ?? Screen.AllScreens[0]).WorkingArea;
        int cw = Math.Max(320, opt.PreviewWidth), ch = Math.Max(180, opt.PreviewHeight);
        int outerW = cw + 16, outerH = ch + ToolbarHeight + StatusHeight + 39;
        _previewBounds = new Rectangle(Math.Max(wa.Left, wa.Right - outerW - 24), wa.Top + 24, outerW, outerH);

        // ---- 画面区（RDP 控件放这里）----
        _hostPanel = new Panel { Dock = DockStyle.Fill, BackColor = Color.Black, Margin = Padding.Empty };

        // ---- 顶部工具栏 ----
        _modeLabel = new Label
        {
            Dock = DockStyle.Fill,
            AutoEllipsis = true,
            ForeColor = Color.FromArgb(228, 238, 245),
            TextAlign = ContentAlignment.MiddleLeft,
            Font = new Font("Microsoft YaHei UI", 8.5f),
            Margin = Padding.Empty,
            Padding = new Padding(2, 1, 0, 0)
        };
        _readonlyButton = CreateToolbarButton("允许操作", 84);
        _topMostButton = CreateToolbarButton("取消置顶", 76);
        _hideButton = CreateToolbarButton("隐藏", 56);
        _readonlyButton.Click += (_, _) => { _readOnly = !_readOnly; ApplyReadOnlyState(); UpdateToolbarVisuals(); };
        _topMostButton.Click += (_, _) => { TopMost = !TopMost; UpdateToolbarVisuals(); };
        _hideButton.Click += (_, _) => SetPreview(false);

        _flow = new FlowLayoutPanel
        {
            Dock = DockStyle.Fill,
            FlowDirection = FlowDirection.RightToLeft,
            WrapContents = false,
            AutoSize = true,
            BackColor = Color.FromArgb(24, 34, 42),
            Margin = Padding.Empty,
            Padding = new Padding(0, 3, 0, 3)
        };
        _flow.Controls.Add(_readonlyButton);
        _flow.Controls.Add(_topMostButton);
        _flow.Controls.Add(_hideButton);

        _toolbarPanel = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 2,
            RowCount = 1,
            BackColor = Color.FromArgb(24, 34, 42),
            Margin = Padding.Empty,
            Padding = new Padding(10, 0, 8, 0)
        };
        _toolbarPanel.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
        _toolbarPanel.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        _toolbarPanel.RowStyles.Add(new RowStyle(SizeType.Percent, 100f));
        _toolbarPanel.Controls.Add(_modeLabel, 0, 0);
        _toolbarPanel.Controls.Add(_flow, 1, 0);

        // ---- 底部状态条 ----
        _statusLabel = new Label
        {
            Dock = DockStyle.Fill,
            AutoEllipsis = true,
            BackColor = Color.FromArgb(16, 16, 19),
            ForeColor = Color.FromArgb(159, 212, 159),
            TextAlign = ContentAlignment.MiddleLeft,
            Font = new Font("Microsoft YaHei UI", 8.5f),
            Padding = new Padding(10, 0, 8, 0),
            Margin = Padding.Empty,
            Text = "正在启动子会话宿主…"
        };

        var table = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 1,
            RowCount = 3,
            Margin = Padding.Empty,
            Padding = Padding.Empty,
            BackColor = Color.FromArgb(24, 34, 42)
        };
        table.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
        table.RowStyles.Add(new RowStyle(SizeType.Absolute, ToolbarHeight));
        table.RowStyles.Add(new RowStyle(SizeType.Percent, 100f));
        table.RowStyles.Add(new RowStyle(SizeType.Absolute, StatusHeight));
        table.Controls.Add(_toolbarPanel, 0, 0);
        table.Controls.Add(_hostPanel, 0, 1);
        table.Controls.Add(_statusLabel, 0, 2);
        Controls.Add(table);

        // 初始：藏在屏幕外
        Bounds = new Rectangle(-32000, -32000, _previewBounds.Width, _previewBounds.Height);

        _timer = new System.Windows.Forms.Timer { Interval = 500 };
        _timer.Tick += (_, _) => OnTick();
    }

    private static Button CreateToolbarButton(string text, int width)
    {
        var b = new Button
        {
            Text = text,
            Width = width,
            Height = 26,
            FlatStyle = FlatStyle.Flat,
            ForeColor = Color.White,
            BackColor = Color.FromArgb(46, 62, 74),
            TabStop = false,
            Cursor = Cursors.Hand,
            Font = new Font("Microsoft YaHei UI", 8.5f),
            Margin = new Padding(6, 0, 0, 0),
            Padding = Padding.Empty
        };
        b.FlatAppearance.BorderSize = 1;
        b.FlatAppearance.BorderColor = Color.FromArgb(78, 98, 114);
        return b;
    }

    // ---------------- 窗口样式（隐藏 / 预览） ----------------

    protected override bool ShowWithoutActivation => !_preview;

    protected override CreateParams CreateParams
    {
        get
        {
            var cp = base.CreateParams;
            cp.ExStyle = (int)ComputePreviewExStyle(cp.ExStyle, _preview);
            return cp;
        }
    }

    internal static nint ComputePreviewExStyle(nint style, bool visible) =>
        visible ? (style & ~(ToolWindow | NoActivate)) | AppWindow
                : (style & ~AppWindow) | ToolWindow | NoActivate;

    private const int ToolWindow = 0x80, AppWindow = 0x40000, NoActivate = 0x08000000, ExStyleIndex = -20;

    protected override void OnShown(EventArgs e)
    {
        base.OnShown(e);
        try
        {
            _server = new HostServer(this, _opt.Port);
            HostLog.Write($"控制端口已监听 127.0.0.1:{_opt.Port}（宿主 pid={Environment.ProcessId} 管理员={Native.IsAdmin()}）");
        }
        catch (Exception ex)
        {
            HostLog.Write("控制端口监听失败: " + ex.Message);
        }
        UpdateToolbarVisuals();
        ApplyPreviewStyle();
        _wantConnected = _opt.Connect;
        if (_opt.Preview) SetPreview(true);
        StartEnvironmentPrepare();
        _timer.Start();
    }

    private void StartEnvironmentPrepare()
    {
        Task.Run(() =>
        {
            Diagnostics.Reset();
            Diagnostics.Advance(SessionStage.Check);
            try { _env = EnvironmentGuard.Ensure(); }
            catch (Exception ex) { _env = new EnvironmentResult { Error = ex.Message }; }
            var env = _env;
            HostLog.Write("环境检查: " + (env?.Summary ?? "") + (env != null && env.Error.Length > 0 ? " | " + env.Error : ""));
            if (env != null && env.Ok) Diagnostics.Note("env ok");
            else Diagnostics.Fail("env", ((env?.Error ?? "") + " | " + (env?.Summary ?? "")).Trim(' ', '|'));
            _envReady = true;
        });
    }

    internal void SetPreview(bool visible, bool? readOnly = null)
    {
        if (_preview && !visible && WindowState == FormWindowState.Normal)
            _previewBounds = Bounds;
        _preview = visible;
        if (readOnly.HasValue) _readOnly = readOnly.Value;
        if (!visible || _readOnly) ReleaseFocus();
        WindowState = FormWindowState.Normal;
        Bounds = visible ? _previewBounds : new Rectangle(-32000, -32000, _previewBounds.Width, _previewBounds.Height);
        Opacity = visible ? 1 : 0;
        if (visible && !Visible) Show();
        ApplyPreviewStyle();
        ApplyReadOnlyState();
        UpdateToolbarVisuals();
        if (visible) Activate();
        HostLog.Write(visible ? "预览窗口已显示" : "预览窗口已隐藏");
    }

    private void ApplyReadOnlyState()
    {
        bool lockInput = _preview && _readOnly;
        if (lockInput) ReleaseFocus();
        _hostPanel.Enabled = !lockInput;
        if (_control != null)
        {
            try { _control.Enabled = !lockInput; } catch { }
        }
    }

    private void ReleaseFocus()
    {
        if (ActiveControl == _control) ActiveControl = null;
    }

    private void UpdateToolbarVisuals()
    {
        Text = _readOnly
            ? "白银之城 · 子会话预览（只读 · 不可点击）"
            : "白银之城 · 子会话预览（可操作）";
        var bg = _readOnly ? Color.FromArgb(20, 42, 46) : Color.FromArgb(46, 36, 22);
        _toolbarPanel.BackColor = bg;
        _flow.BackColor = bg;
        _modeLabel.Text = _readOnly
            ? "只读模式：仅观看画面，已锁定键鼠输入（防误触游戏）"
            : "可操作模式：鼠标与键盘输入将发送到子会话";
        _readonlyButton.Text = _readOnly ? "允许操作" : "切回只读";
        _topMostButton.Text = TopMost ? "取消置顶" : "置顶";
    }

    private void ApplyPreviewStyle()
    {
        if (!IsHandleCreated) return;
        nint style = GetWindowLongPtr(Handle, ExStyleIndex);
        nint next = ComputePreviewExStyle(style, _preview);
        if (style != next) SetWindowLongPtr(Handle, ExStyleIndex, next);
        const uint FrameChangedNoActivate = 0x20 | 0x10 | 0x02 | 0x01;
        SetWindowPos(Handle, _preview ? IntPtr.Zero : new IntPtr(1), 0, 0, 0, 0,
            FrameChangedNoActivate | (_preview ? 0x04u : 0)); // 隐藏时 HWND_BOTTOM
        try
        {
            if (_taskbar == null)
            {
                var type = Type.GetTypeFromCLSID(new Guid("56FDF344-FD6D-11D0-958A-006097C9A090"))!;
                _taskbar = (ITaskbarList)Activator.CreateInstance(type)!;
                _taskbar.HrInit();
            }
            if (_preview) _taskbar.AddTab(Handle);
            else _taskbar.DeleteTab(Handle);
        }
        catch (Exception)
        {
            // Explorer 不在也没关系
        }
    }

    protected override void WndProc(ref Message message)
    {
        if (!_preview && message.Msg == 0x0021) // WM_MOUSEACTIVATE
        {
            message.Result = new IntPtr(4); // MA_NOACTIVATEANDEAT
            return;
        }
        if (!_preview && message.Msg == 0x0086) message.WParam = IntPtr.Zero; // WM_NCACTIVATE
        if (message.Msg == 0x0112 && (((long)message.WParam) & 0xFFF0) == 0xF020) // SC_MINIMIZE
        {
            SetPreview(false);
            return;
        }
        base.WndProc(ref message);
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        if (e.CloseReason == CloseReason.UserClosing && !_exiting)
        {
            e.Cancel = true;
            SetPreview(false); // 关窗只藏起来，不断会话
            return;
        }
        try { _timer.Stop(); } catch { }
        try { DoDisconnect(); } catch { }
        try { _server?.Dispose(); } catch { }
        DisposeControl();
        base.OnFormClosing(e);
    }

    // ---------------- 原生子会话连接 ----------------

    private static string ResolveClsid()
    {
        for (int version = 12; version >= 10; version--)
        {
            try
            {
                using var key = Registry.ClassesRoot.OpenSubKey($@"MsTscAx.MsTscAx.{version}\CLSID");
                if (key?.GetValue(null) is string value && Guid.TryParse(value, out _)) return value;
            }
            catch { }
        }
        return "{8B918B82-7985-4C24-89DF-C33AD2BBFBCD}";
    }

    private static void TrySet(Action a, string name)
    {
        try { a(); }
        catch (Exception ex) { HostLog.Write($"RDP 设置 {name} 失败（忽略）: {ex.Message}"); }
    }

    private void StartConnect()
    {
        if (!_envReady) return;
        var env = _env;
        if (env == null || !env.ChildSessionsEnabled)
        {
            HostLog.Write("系统子会话未开启，暂不能连接: " + (env?.Error ?? "环境未就绪"));
            Diagnostics.Fail("env", "系统子会话未开启: " + (env?.Error ?? "环境未就绪"));
            _nextConnectAt = DateTime.Now.AddSeconds(5);
            return;
        }
        DisposeControl();

        Diagnostics.Reset();
        // 上次异常退出可能留下断开的子会话：只清当前用户的，按「会话+进程枚举」确认清空后才继续
        if (SessionExit.TryChild(out uint slot) && slot != SessionExit.NoChild)
        {
            Diagnostics.Note($"stale-slot={slot}");
            if (slot == Native.CurrentSessionId())
            {
                HostLog.Write($"子会话槽 {slot} 与当前桌面相同，异常，不连接");
                Diagnostics.Fail("stale-slot", $"子会话槽 {slot} 与当前桌面相同");
                _nextConnectAt = DateTime.Now.AddSeconds(5);
                return;
            }
            HostLog.Write($"发现残留子会话 {slot}（状态 {SessionExit.State(slot)}，用户 {SessionExit.UserOf(slot)}，登录 {SessionExit.LogonOf(slot)}），先清理");
            var (cok, cmsg) = SessionExit.CleanStale(slot);
            if (!cok)
            {
                HostLog.Write("清理残留子会话失败，不连接: " + cmsg);
                Diagnostics.Fail("stale-slot", cmsg);
                _nextConnectAt = DateTime.Now.AddSeconds(5);
                return;
            }
            HostLog.Write($"残留子会话 {slot} 已清空");
        }
        SessionExit.Forget();
        _ownedSid = 0;

        // 子会话登录会跑当前账户的开机启动项（HKCU/HKLM Run、RunOnce、启动文件夹）：连接前先暂存并移除，就绪后立刻恢复
        Diagnostics.Advance(SessionStage.Guard);
        StartupGuard.Suppress();
        Diagnostics.Advance(SessionStage.Connect);

        try
        {
            var ax = new RdpAx(ResolveClsid()) { Dock = DockStyle.Fill, TabStop = false };
            _control = ax;
            ((ISupportInitialize)ax).BeginInit();
            _hostPanel.Controls.Add(ax);
            ((ISupportInitialize)ax).EndInit();
            ax.CreateControl();
            object ocx = ax.Ocx;

            // 关键：连本机「子会话」而不是远程主机 —— 自动用当前登录账户进入，不用账号密码
            object child = true;
            ((IRdpExtendedSettings)ocx).SetProperty("ConnectToChildSession", ref child);

            dynamic rdp = ocx;
            rdp.Server = "localhost";
            rdp.DesktopWidth = _opt.DesktopWidth;
            rdp.DesktopHeight = _opt.DesktopHeight;
            rdp.ColorDepth = 32;

            dynamic adv = rdp.AdvancedSettings9;
            TrySet(() => adv.EnableWindowsKey = 0, "EnableWindowsKey");
            TrySet(() => adv.GrabFocusOnConnect = false, "GrabFocusOnConnect");
            TrySet(() => adv.allowBackgroundInput = 0, "allowBackgroundInput");
            TrySet(() => adv.DisplayConnectionBar = false, "DisplayConnectionBar");
            TrySet(() => adv.PinConnectionBar = false, "PinConnectionBar");
            TrySet(() => adv.SmartSizing = true, "SmartSizing");
            TrySet(() => adv.RedirectDrives = false, "RedirectDrives");
            TrySet(() => adv.RedirectPrinters = false, "RedirectPrinters");
            TrySet(() => adv.EnableCredSspSupport = true, "EnableCredSspSupport");
            TrySet(() => adv.AuthenticationLevel = 2, "AuthenticationLevel");
            TrySet(() => rdp.SecuredSettings2.KeyboardHookMode = 0, "KeyboardHookMode");

            // RDP ActiveX 事件（OnConnecting=1 / OnConnected=2 / OnLoginComplete=3 / OnDisconnected=4 / OnFatalError=10 / OnLogonError=23）
            var evt = new Guid("336D5562-EFA8-482E-8CB3-C5C0FC7A7DB6");
            _evConnected = () => { HostLog.Write("RDP 事件: OnConnected"); Diagnostics.Advance(SessionStage.RdpConnected); };
            _evLogin = () => { _loginComplete = true; _loginAt = DateTime.Now; HostLog.Write("RDP 事件: OnLoginComplete"); Diagnostics.Advance(SessionStage.Logon); };
            _evDisconnected = reason =>
            {
                HostLog.Write($"RDP 事件: OnDisconnected reason={reason}");
                Diagnostics.RdpDisconnected(reason);
                if (_wantConnected && !_exiting) _rdpDropped = true;
            };
            _evFatal = code =>
            {
                HostLog.Write($"RDP 事件: OnFatalError code=0x{code:X8}");
                Diagnostics.RdpFatal(code);
            };
            _evLogonError = code =>
            {
                HostLog.Write($"RDP 事件: OnLogonError code=0x{code:X8} ({code})");
                Diagnostics.LogonError(code);
            };
            ComEventsHelper.Combine(ocx, evt, 2, _evConnected);
            ComEventsHelper.Combine(ocx, evt, 3, _evLogin);
            ComEventsHelper.Combine(ocx, evt, 4, _evDisconnected);
            ComEventsHelper.Combine(ocx, evt, 10, _evFatal);
            ComEventsHelper.Combine(ocx, evt, 23, _evLogonError);

            _loginComplete = false;
            _loginAt = DateTime.MinValue;
            _rdpDropped = false;
            _connecting = true;
            _childSid = 0;
            _attemptAt = DateTime.Now;
            _connectAttempts++;
            rdp.Connect();
            HostLog.Write($"开始连接本机子会话（第 {_connectAttempts} 次，系统子会话 + 当前账户 {Environment.UserName}）");
        }
        catch (Exception ex)
        {
            HostLog.Write("创建/连接 RDP 控件失败: " + ex.Message);
            Diagnostics.Fail("connect-exception", ex.Message);
            DisposeControl();
            _nextConnectAt = DateTime.Now.AddSeconds(5);
        }
        ApplyReadOnlyState();
    }

    private void DisposeControl()
    {
        StartupGuard.Restore(); // 断开 / 超时 / 退出时把暂存的 Run 项写回（幂等）
        var c = _control;
        _control = null;
        _connected = false;
        _connecting = false;
        _loginComplete = false;
        _childSid = 0;
        _evConnected = null;
        _evLogin = null;
        _evDisconnected = null;
        _evFatal = null;
        _evLogonError = null;
        if (c != null)
        {
            try
            {
                dynamic rdp = c.Ocx;
                if (Convert.ToInt32(rdp.Connected) != 0) rdp.Disconnect();
            }
            catch { }
            try
            {
                _hostPanel.Controls.Remove(c);
                c.Dispose();
            }
            catch { }
        }
    }

    private bool ReadConnected()
    {
        var c = _control;
        if (c == null) return false;
        try
        {
            dynamic rdp = c.Ocx;
            return Convert.ToInt32(rdp.Connected) != 0;
        }
        catch
        {
            return false;
        }
    }

    private void OnTick()
    {
        if (!_envReady)
        {
            UpdateStatusText();
            return;
        }

        if (_rdpDropped)
        {
            _rdpDropped = false;
            if (_connected || _connecting)
            {
                HostLog.Write("子会话 RDP 连接断开（事件通知）");
                Diagnostics.Note("rdp dropped");
                DisposeControl();
                if (_wantConnected) _nextConnectAt = DateTime.Now.AddSeconds(3);
            }
        }

        if (_wantConnected && !_connected && !_connecting && DateTime.Now >= _nextConnectAt)
            StartConnect();

        if (_connecting && _control != null)
        {
            bool conn = ReadConnected();
            if (conn)
            {
                if (_childSid == 0 && Native.TryGetChildSessionId(out uint sid))
                {
                    _childSid = (int)sid;
                    HostLog.Write($"取得子会话号: {sid}（状态 {SessionExit.State(sid)}，登录 {SessionExit.LogonOf(sid)}）");
                    Diagnostics.Note($"sid={sid}");
                }
                if (_childSid > 0)
                {
                    uint csid = (uint)_childSid;
                    // 登录完成 + 子会话桌面出现 explorer（或登录完成后等 3 秒）才算就绪，之后才允许往里起进程
                    bool ready = _loginComplete && (Native.SessionHasShell(csid) || (DateTime.Now - _loginAt) > TimeSpan.FromSeconds(3));
                    if (ready)
                    {
                        _connected = true;
                        _connecting = false;
                        _connectAttempts = 0;
                        _ownedSid = (int)csid;
                        bool memo = SessionExit.Remember(csid);
                        HostLog.Write($"子会话已就绪 session={csid} 用户={Environment.UserName} 退出确认={(memo ? "已记住登录时间" : "未记住（会话槽/登录时间不可用）")}");
                        Diagnostics.Advance(SessionStage.Ready);
                        StartupGuard.Restore();
                        _sweepsLeft = 3;
                        _nextSweepAt = DateTime.MinValue;
                    }
                }
            }
            else if ((DateTime.Now - _attemptAt) > TimeSpan.FromSeconds(20))
            {
                HostLog.Write("连接子会话超时（20 秒），5 秒后重试");
                Diagnostics.Fail("timeout", "连接子会话超时（20 秒）");
                DisposeControl();
                _nextConnectAt = DateTime.Now.AddSeconds(5);
            }
        }
        else if (_connected && !ReadConnected())
        {
            HostLog.Write("子会话连接已断开");
            Diagnostics.Note("rdp disconnected");
            DisposeControl();
            if (_wantConnected) _nextConnectAt = DateTime.Now.AddSeconds(3);
        }

        // 子会话就绪后在子会话里清扫启动残留（计划任务 / UWP 启动项拉起的进程），共扫 3 次
        if (_connected && _sweepsLeft > 0 && DateTime.Now >= _nextSweepAt)
        {
            _sweepsLeft--;
            _nextSweepAt = DateTime.Now.AddSeconds(5);
            uint swsid = (uint)_childSid;
            Task.Run(() => StartupGuard.Sweep(swsid));
        }

        UpdateStatusText();
    }

    /// <summary>注销子会话（里面的游戏 / 脚本全部结束）并断开 RDP。返回是否确认注销成功。</summary>
    private (bool ok, string msg) DoDisconnect()
    {
        _wantConnected = false;
        _rdpDropped = false;
        SetPreview(false);
        _loginComplete = false;
        uint sid = _ownedSid > 0 ? (uint)_ownedSid : (uint)_childSid;
        Diagnostics.Advance(SessionStage.Disconnect);

        // 先断开 RDP 控件，再做注销；注销走「记住的会话号 + 登录时间戳 + 会话/进程枚举确认」
        DisposeControl();
        bool ok = true;
        string msg = "";
        if (sid != 0)
        {
            Diagnostics.Advance(SessionStage.Logoff);
            var (lok, lmsg) = SessionExit.LogoffAndConfirm(sid);
            ok = lok;
            msg = lmsg;
            if (lok)
            {
                _ownedSid = 0;
                Diagnostics.Advance(SessionStage.Closed);
            }
            else
            {
                HostLog.Write("子会话退出未确认: " + lmsg);
            }
        }
        else
        {
            Diagnostics.Advance(SessionStage.Closed);
        }
        HostLog.Write(ok ? "子会话已注销并断开" : "子会话已断开（" + msg + "）");
        return (ok, msg);
    }

    // ---------------- 状态文字 ----------------

    private void UpdateStatusText()
    {
        string state = !_envReady ? "准备中…"
            : !_wantConnected ? "未连接"
            : _connected ? $"● 已连接（会话 {_childSid}）"
            : _connecting ? "连接中…"
            : "重连中…";
        string mode = _connected && !_readOnly ? "可操作" : "只读";
        string extra = ReadTaskSummary();
        string text = $"{state} · {mode}" + (extra.Length > 0 ? "  |  " + extra : "");
        if (_statusLabel.Text != text) _statusLabel.Text = text;
    }

    private string ReadTaskSummary()
    {
        string own = "";
        try
        {
            string p = Path.Combine(_opt.AppDir, "bg_state.json");
            if (File.Exists(p))
            {
                using var doc = JsonDocument.Parse(File.ReadAllText(p));
                var root = doc.RootElement;
                string job = root.TryGetProperty("job", out var j) ? j.GetString() ?? "?" : "?";
                string phase = root.TryGetProperty("phase", out var ph) ? ph.GetString() ?? "?" : "?";
                own = $"{job} · {phase}";
            }
        }
        catch { }
        string line = ReadLastLine(Path.Combine(_opt.AppDir, "auto.log"));
        if (line.Length > 90) line = line[..90];
        return line.Length > 0 ? (own.Length > 0 ? own + "  |  " + line : line) : own;
    }

    private static string ReadLastLine(string path)
    {
        try
        {
            using var fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            long n = fs.Length;
            int len = (int)Math.Min(4096, n);
            fs.Seek(n - len, SeekOrigin.Begin);
            var buf = new byte[len];
            int read = fs.Read(buf, 0, len);
            var text = Encoding.UTF8.GetString(buf, 0, read).TrimEnd();
            int idx = text.LastIndexOf('\n');
            return idx >= 0 ? text[(idx + 1)..].Trim() : text.Trim();
        }
        catch
        {
            return "";
        }
    }

    // ---------------- 控制端口（127.0.0.1 文本命令） ----------------

    internal string HandleCommandFromServer(string cmd)
    {
        // launch 要在子会话里起进程（建 SYSTEM 任务 + 等待，几秒钟），直接在控制线程里做，不占界面线程
        if (cmd.StartsWith("launch ", StringComparison.OrdinalIgnoreCase))
            return HandleLaunch(cmd.Substring(7).Trim());
        try
        {
            if (IsDisposed) return "{\"ok\":false,\"error\":\"closing\"}";
            return (string)Invoke(new Func<string, string>(HandleCommand), cmd);
        }
        catch (Exception ex)
        {
            return JsonSerializer.Serialize(new { ok = false, error = ex.Message });
        }
    }

    private string HandleLaunch(string b64)
    {
        try
        {
            if (!_connected || _childSid <= 0)
                return JsonSerializer.Serialize(new { ok = false, error = "子会话未连接" });
            byte[] raw = Convert.FromBase64String(b64);
            var req = JsonSerializer.Deserialize<LaunchRequest>(Encoding.UTF8.GetString(raw));
            if (req == null) return JsonSerializer.Serialize(new { ok = false, error = "launch 参数为空" });
            var (ok, pid, err) = SessionLauncher.LaunchInSession((uint)_childSid, req);
            return JsonSerializer.Serialize(new { ok, pid, error = err });
        }
        catch (Exception ex)
        {
            return JsonSerializer.Serialize(new { ok = false, error = ex.Message });
        }
    }

    private string HandleCommand(string raw)
    {
        var parts = raw.Split(' ', StringSplitOptions.RemoveEmptyEntries);
        string op = parts.Length > 0 ? parts[0].ToLowerInvariant() : "status";
        string arg = parts.Length > 1 ? parts[1].ToLowerInvariant() : "";
        try
        {
            switch (op)
            {
                case "status":
                case "ping":
                    break;
                case "preview":
                case "show":
                    if (op == "show") SetPreview(true);
                    else SetPreview(!(arg is "off" or "hide" or "0" or "false"));
                    break;
                case "hide":
                    SetPreview(false);
                    break;
                case "readonly":
                    if (arg is "on" or "1" or "true") _readOnly = true;
                    else if (arg is "off" or "0" or "false") _readOnly = false;
                    else _readOnly = !_readOnly;
                    ApplyReadOnlyState();
                    UpdateToolbarVisuals();
                    break;
                case "topmost":
                    if (arg is "on" or "1" or "true") TopMost = true;
                    else if (arg is "off" or "0" or "false") TopMost = false;
                    else TopMost = !TopMost;
                    UpdateToolbarVisuals();
                    break;
                case "bounds":
                    if (TryParseBounds(raw.Substring(op.Length).Trim(), out var r))
                    {
                        _previewBounds = r;
                        if (_preview) Bounds = r;
                    }
                    else
                    {
                        return JsonSerializer.Serialize(new { ok = false, error = "bounds 需要 x,y,w,h" });
                    }
                    break;
                case "connect":
                    _wantConnected = true;
                    _nextConnectAt = DateTime.MinValue;
                    break;
                case "disconnect":
                    var dr = DoDisconnect();
                    return JsonSerializer.Serialize(new
                    {
                        ok = dr.ok,
                        state = "disconnected",
                        logoff_ok = dr.ok,
                        error = dr.msg,
                        connected = false,
                        session_id = 0,
                        preview = _preview,
                        pid = Environment.ProcessId
                    });
                case "quit":
                case "exit":
                    BeginInvoke(new Action(ExitHost));
                    break;
                default:
                    return JsonSerializer.Serialize(new { ok = false, error = "unknown command: " + op });
            }
            return StatusJson();
        }
        catch (Exception ex)
        {
            return JsonSerializer.Serialize(new { ok = false, error = ex.Message });
        }
    }

    private static bool TryParseBounds(string s, out Rectangle r)
    {
        r = Rectangle.Empty;
        var nums = s.Split(new[] { ',', ' ' }, StringSplitOptions.RemoveEmptyEntries);
        if (nums.Length != 4) return false;
        if (!int.TryParse(nums[0], out int x) || !int.TryParse(nums[1], out int y) ||
            !int.TryParse(nums[2], out int w) || !int.TryParse(nums[3], out int h)) return false;
        if (w < 320 || h < 240) return false;
        r = new Rectangle(x, y, w, h);
        return true;
    }

    private string StatusJson()
    {
        string state = !_envReady ? "starting"
            : !_wantConnected ? "disconnected"
            : _connected ? "connected"
            : _connecting ? "connecting"
            : "retrying";
        var env = _env;
        return JsonSerializer.Serialize(new
        {
            ok = true,
            state,
            connected = _connected,
            want = _wantConnected,
            preview = _preview,
            @readonly = _readOnly,
            topmost = TopMost,
            bounds = $"{_previewBounds.X},{_previewBounds.Y},{_previewBounds.Width},{_previewBounds.Height}",
            attempts = _connectAttempts,
            pid = Environment.ProcessId,
            session_id = _childSid,
            session_owned = _ownedSid,
            child_slot = SessionExit.SlotText(),
            startup_guard = StartupGuard.StatusText(),
            diag = Diagnostics.Snapshot(),
            user = Environment.UserName,
            admin = env?.Admin ?? Native.IsAdmin(),
            env_ready = _envReady,
            env_error = env?.Error ?? "",
            child_sessions = env?.ChildSessionsEnabled ?? false
        });
    }

    private void ExitHost()
    {
        _exiting = true;
        _wantConnected = false;
        try { _timer.Stop(); } catch { }
        try { DoDisconnect(); } catch { }
        try { _server?.Dispose(); } catch { }
        DisposeControl();
        Close();
        Application.Exit();
    }

    // ---------------- Win32 / COM ----------------

    private sealed class RdpAx : AxHost
    {
        public RdpAx(string clsid) : base(clsid) { }
        public object Ocx => GetOcx() ?? throw new InvalidOperationException("RDP ActiveX 不可用");
    }

    [ComImport, Guid("302D8188-0052-4807-806A-362B628F9AC5"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IRdpExtendedSettings
    {
        void SetProperty([MarshalAs(UnmanagedType.BStr)] string name, [In] ref object value);
    }

    [ComImport, Guid("56FDF342-FD6D-11D0-958A-006097C9A090"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface ITaskbarList
    {
        void HrInit();
        void AddTab(IntPtr window);
        void DeleteTab(IntPtr window);
    }

    [DllImport("user32.dll", EntryPoint = "GetWindowLongPtrW")]
    private static extern nint GetWindowLongPtr(IntPtr window, int index);

    [DllImport("user32.dll", EntryPoint = "SetWindowLongPtrW")]
    private static extern nint SetWindowLongPtr(IntPtr window, int index, nint value);

    [DllImport("user32.dll")]
    private static extern bool SetWindowPos(IntPtr window, IntPtr after, int x, int y, int width, int height, uint flags);
}