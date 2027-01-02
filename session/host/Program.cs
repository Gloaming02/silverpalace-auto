using System.Net.Sockets;
using System.Text;

namespace SilverPalace.SessionHost;

/// <summary>命令行选项：启动隐藏宿主 / 直接显示预览等。</summary>
internal sealed class HostOptions
{
    public int DesktopWidth = 1920;
    public int DesktopHeight = 1080;
    public int Port = 47322;
    public bool Connect = true;      // 启动后立即连接子会话
    public bool Preview = false;     // 启动后直接显示预览窗口
    public bool ReadOnly = true;     // 预览默认只读（锁定键鼠）
    public bool TopMost = true;      // 预览默认置顶
    public bool NoElevate = false;   // 测试用：不自动提权
    public int PreviewWidth = 960;   // 预览画面区宽（16:9）
    public int PreviewHeight = 540;
    public string AppDir = "";       // bg_state.json / auto.log 所在目录
    public string LogFile = "";

    public static HostOptions Parse(string[] args)
    {
        var o = new HostOptions();
        string exeDir = AppContext.BaseDirectory; // 以 "\" 结尾（…\SilverPalaceAuto\host\）
        o.AppDir = Path.GetFullPath(Path.Combine(exeDir, "..", "app"));
        o.LogFile = Path.GetFullPath(Path.Combine(exeDir, "..", "logs", "session_host.log"));

        for (int i = 0; i < args.Length; i++)
        {
            string a = args[i].ToLowerInvariant();
            string? Next() => i + 1 < args.Length ? args[++i] : null;
            switch (a)
            {
                case "--width": if (int.TryParse(Next(), out var w) && w >= 800) o.DesktopWidth = w; break;
                case "--height": if (int.TryParse(Next(), out var h) && h >= 600) o.DesktopHeight = h; break;
                case "--port": if (int.TryParse(Next(), out var p) && p > 0) o.Port = p; break;
                case "--preview-width": if (int.TryParse(Next(), out var pw) && pw >= 320) o.PreviewWidth = pw; break;
                case "--preview-height": if (int.TryParse(Next(), out var ph) && ph >= 180) o.PreviewHeight = ph; break;
                case "--app-dir": o.AppDir = Next() ?? o.AppDir; break;
                case "--log": o.LogFile = Next() ?? o.LogFile; break;
                case "--no-connect": o.Connect = false; break;
                case "--preview": o.Preview = true; break;
                case "--no-readonly": o.ReadOnly = false; break;
                case "--no-topmost": o.TopMost = false; break;
                case "--no-elevate": o.NoElevate = true; break;
            }
        }
        return o;
    }
}

internal static class HostLog
{
    private static readonly object Gate = new();
    public static string FilePath = "";

    public static void Write(string message)
    {
        try
        {
            if (string.IsNullOrEmpty(FilePath)) return;
            lock (Gate)
            {
                Directory.CreateDirectory(Path.GetDirectoryName(FilePath)!);
                File.AppendAllText(FilePath, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss ") + message + "\n", new UTF8Encoding(false));
            }
        }
        catch
        {
            // 日志失败不影响宿主
        }
    }
}

internal static class Program
{
    [STAThread]
    private static int Main(string[] args)
    {
        var opt = HostOptions.Parse(args);
        HostLog.FilePath = opt.LogFile;

        // SYSTEM 计划任务拉起的一次性启动器（--launch-worker <job.json>）
        int lw = Array.IndexOf(args, "--launch-worker");
        if (lw >= 0 && lw + 1 < args.Length)
            return SessionLauncher.RunWorker(args[lw + 1]);

        // 宿主需要管理员权限（开启系统子会话 / 建 SYSTEM 启动任务 / 注销子会话）：没有就请求 UAC 重新启动自己
        if (!opt.NoElevate && !Native.IsAdmin())
        {
            string exe = Environment.ProcessPath ?? Application.ExecutablePath;
            IntPtr r = Native.ShellExecuteW(IntPtr.Zero, "runas", exe, JoinArgs(args), AppContext.BaseDirectory, 0);
            if ((long)r <= 32) HostLog.Write("请求管理员权限失败（UAC 被取消？）: " + r);
            return 0;
        }

        // 独立恢复入口：SilverPalaceSessionHost.exe --restore-startup [--silent]
        // 上次异常退出没来得及把启动项写回时用（也会在下次启动宿主时自动兜底恢复）
        if (args.Any(a => a.Equals("--restore-startup", StringComparison.OrdinalIgnoreCase)))
        {
            bool silent = args.Any(a => a.Equals("--silent", StringComparison.OrdinalIgnoreCase));
            if (ForwardToExisting(opt.Port, "status"))
            {
                var busy = (false, "子会话宿主正在运行：请先退出宿主（或稍后重试）再恢复启动项。");
                HostLog.Write("恢复启动项（--restore-startup）跳过: 宿主仍在运行");
                if (!silent)
                {
                    try { MessageBox.Show(busy.Item2, "SilverPalace 子会话宿主 · 恢复启动项", MessageBoxButtons.OK, MessageBoxIcon.Warning); } catch { }
                }
                return 1;
            }
            var res = StartupGuard.RestoreWithResult();
            HostLog.Write("恢复启动项（--restore-startup）: " + res.msg);
            if (!silent)
            {
                try
                {
                    MessageBox.Show(res.msg, "SilverPalace 子会话宿主 · 恢复启动项", MessageBoxButtons.OK,
                        res.ok ? MessageBoxIcon.Information : MessageBoxIcon.Warning);
                }
                catch { }
            }
            return res.ok ? 0 : 1;
        }

        // 已有实例在跑：把命令转给它（双击 exe = 显示预览）后直接退出
        if (!args.Contains("--allow-multi") && ForwardToExisting(opt.Port, "preview on"))
            return 0;

        // 上次异常退出可能没来得及把暂存的开机启动项写回去：启动时兜底恢复
        try { StartupGuard.RestorePending(); } catch (Exception ex) { HostLog.Write("StartupGuard 恢复失败: " + ex.Message); }

        Application.SetHighDpiMode(HighDpiMode.PerMonitorV2);
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        try
        {
            Application.Run(new HostForm(opt));
        }
        catch (Exception ex)
        {
            HostLog.Write("致命错误: " + ex);
            return 1;
        }
        return 0;
    }

    private static string JoinArgs(string[] args)
    {
        var sb = new StringBuilder();
        foreach (var a in args)
        {
            if (sb.Length > 0) sb.Append(' ');
            if (a.Length > 0 && a.IndexOfAny(new[] { ' ', '\t', '"' }) < 0) sb.Append(a);
            else sb.Append('"').Append(a.Replace("\"", "\\\"")).Append('"');
        }
        return sb.ToString();
    }

    private static bool ForwardToExisting(int port, string command)
    {
        try
        {
            using var client = new TcpClient();
            var iar = client.BeginConnect("127.0.0.1", port, null, null);
            if (!iar.AsyncWaitHandle.WaitOne(300)) return false;
            client.EndConnect(iar);
            client.ReceiveTimeout = 1500;
            using var stream = client.GetStream();
            var bytes = Encoding.UTF8.GetBytes(command + "\n");
            stream.Write(bytes, 0, bytes.Length);
            using var reader = new StreamReader(stream, Encoding.UTF8);
            return !string.IsNullOrEmpty(reader.ReadLine());
        }
        catch
        {
            return false;
        }
    }
}