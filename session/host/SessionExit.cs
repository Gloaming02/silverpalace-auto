using System.Diagnostics;
using System.Runtime.InteropServices;

namespace SilverPalace.SessionHost;

/// <summary>
/// 子会话退出确认（参考 AzurPromilia-AutoPilot 的 SessionExit）：
///   - 子会话槽（WTSGetChildSessionId）：0xFFFFFFFF 表示没有子会话，其它值是当前子会话号；
///   - 用 WTSQuerySessionInformation 的登录时间戳（WTSINFOW.LogonTime @ 200）确认「这就是我们连的那个会话」，
///     会话号被系统复用时拒绝注销，不盲注销；
///   - 注销后不只看会话号消失：枚举会话 + 进程（WTSEnumerateSessions / WTSEnumerateProcesses），
///     会话不存在（或已被新登录复用且子会话槽为空）并且会话里没有任何进程，才算确认退出。
/// </summary>
internal static class SessionExit
{
    public const uint NoChild = 0xFFFFFFFF; // WTSGetChildSessionId 的「没有子会话」哨兵
    private const int WTSSessionInfo = 24;

    public sealed record ChildLogon(uint Id, long Logon);

    private static ChildLogon? _owned;
    public static ChildLogon? Owned => _owned;

    // WTSINFOW（Size=216）：State@0, SessionId@4, LogonTime@200（本机实测 CurrentTime@208）
    [StructLayout(LayoutKind.Explicit, Size = 216)]
    private struct WtsInfo
    {
        [FieldOffset(0)] public int State;
        [FieldOffset(4)] public int Id;
        [FieldOffset(200)] public long Logon;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct WtsSessionInfo { public int Id; public nint Station; public int State; }

    [StructLayout(LayoutKind.Sequential)]
    private struct WtsProcessInfo { public int SessionId; public int Pid; public nint Name; public nint Sid; }

    [DllImport("wtsapi32.dll", SetLastError = true)]
    private static extern bool WTSGetChildSessionId(out uint id);

    [DllImport("wtsapi32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern bool WTSQuerySessionInformationW(nint server, int session, int infoClass, out nint data, out int bytes);

    [DllImport("wtsapi32.dll", SetLastError = true)]
    private static extern bool WTSLogoffSession(nint server, uint session, bool wait);

    [DllImport("wtsapi32.dll", SetLastError = true)]
    private static extern bool WTSEnumerateSessionsW(nint server, int reserved, int version, out nint info, out int count);

    [DllImport("wtsapi32.dll", SetLastError = true)]
    private static extern bool WTSEnumerateProcessesW(nint server, int reserved, int version, out nint info, out int count);

    [DllImport("wtsapi32.dll")]
    private static extern void WTSFreeMemory(nint memory);

    /// <summary>读子会话槽。返回 false = 查询失败；id == NoChild 表示当前没有子会话。</summary>
    public static bool TryChild(out uint id)
    {
        if (WTSGetChildSessionId(out id)) return true;
        return Marshal.GetLastWin32Error() == 1168 && id == NoChild; // ERROR_NOT_FOUND：没有子会话
    }

    public static string SlotText()
    {
        if (!TryChild(out uint id)) return "unknown";
        return id == NoChild ? "empty" : id.ToString();
    }

    /// <summary>会话状态（WTS_CONNECTSTATE_CLASS）：0=活动 4=断开 … 找不到返回 -1。</summary>
    public static int State(uint id)
    {
        if (!WTSEnumerateSessionsW(0, 0, 1, out nint p, out int n)) return -1;
        try
        {
            int sz = Marshal.SizeOf<WtsSessionInfo>();
            for (int i = 0; i < n; i++)
            {
                var s = Marshal.PtrToStructure<WtsSessionInfo>(p + i * sz);
                if (s.Id == (int)id) return s.State;
            }
            return -1;
        }
        finally { WTSFreeMemory(p); }
    }

    private static WtsInfo? Info(uint id)
    {
        if (!WTSQuerySessionInformationW(0, (int)id, WTSSessionInfo, out nint data, out int size)) return null;
        try
        {
            if (size < Marshal.SizeOf<WtsInfo>()) return null;
            var info = Marshal.PtrToStructure<WtsInfo>(data);
            return info.Id == (int)id ? info : null;
        }
        finally { WTSFreeMemory(data); }
    }

    public static long LogonOf(uint id) => Info(id)?.Logon ?? 0;

    public static string? UserOf(uint id)
    {
        const int WTSUserName = 5;
        if (!WTSQuerySessionInformationW(0, (int)id, WTSUserName, out nint data, out int size) || data == IntPtr.Zero) return null;
        try { return Marshal.PtrToStringUni(data); }
        finally { WTSFreeMemory(data); }
    }

    private static int CountProcesses(uint id)
    {
        if (!WTSEnumerateProcessesW(0, 0, 1, out nint p, out int n)) return -1;
        try
        {
            int sz = Marshal.SizeOf<WtsProcessInfo>(), matches = 0;
            for (int i = 0; i < n; i++)
            {
                var e = Marshal.PtrToStructure<WtsProcessInfo>(p + i * sz);
                if (e.SessionId == (int)id) matches++;
            }
            return matches;
        }
        finally { WTSFreeMemory(p); }
    }

    /// <summary>记下「这是我们连上的子会话」：子会话槽等于它，且登录时间戳已知。</summary>
    public static bool Remember(uint id)
    {
        if (id == 0 || id == NoChild || id == Native.CurrentSessionId()) return false;
        if (_owned != null) return _owned.Id == id;
        if (!TryChild(out uint cur) || cur != id) return false;
        long logon = LogonOf(id);
        if (logon <= 0) return false;
        _owned = new ChildLogon(id, logon);
        HostLog.Write($"[退出确认] 记住子会话 id={id} 登录时间={DateTime.FromFileTime(logon):HH:mm:ss}");
        return true;
    }

    public static void Forget() => _owned = null;

    /// <summary>该会话号现在是否仍是我们当初登录的那个（登录时间戳一致）。</summary>
    public static bool Matches(uint id)
    {
        if (_owned is not { } o || o.Id != id) return false;
        return Info(id) is { } cur && cur.Logon == o.Logon;
    }

    /// <summary>确认会话已清空：会话不存在（或已被新登录复用且子会话槽为空），并且会话里没有任何进程。</summary>
    public static bool Confirmed(uint sid)
    {
        bool replaced = false;
        if (_owned is { } o && o.Id == sid && Info(sid) is { } cur && cur.Logon > o.Logon) replaced = true;
        if (replaced)
        {
            if (!TryChild(out uint c) || c != NoChild) return false;
        }
        else if (State(sid) != -1) return false;
        return CountProcesses(sid) == 0;
    }

    /// <summary>
    /// 注销并确认退出。只注销「我们记住的那个会话」；会话号被复用、身份不符时拒绝。
    /// 成功确认后清掉记住的会话身份。
    /// </summary>
    public static (bool ok, string msg) LogoffAndConfirm(uint sid)
    {
        if (sid == 0) return (true, "");
        if (sid == Native.CurrentSessionId()) return (false, "拒绝注销当前桌面所在的会话");
        if (_owned is not { } o || o.Id != sid)
            return (false, $"会话 {sid} 不是本宿主记住的子会话，拒绝注销");
        var cur = Info(sid);
        if (cur == null)
        {
            if (!Confirmed(sid)) return (false, $"会话 {sid} 已消失，但进程仍未清空");
            _owned = null;
            return (true, "");
        }
        if (cur.Value.Logon != o.Logon)
            return (false, $"会话 {sid} 已被其它登录复用（登录时间不符），不注销");

        bool sent = WTSLogoffSession(0, sid, false);
        HostLog.Write($"[退出确认] WTSLogoffSession({sid}) -> {sent} err={(sent ? 0 : Marshal.GetLastWin32Error())}");
        if (!sent)
        {
            // 兜底：在子会话里执行 shutdown /l /f
            var lr = SessionLauncher.LaunchInSession(sid, new LaunchRequest
            {
                exe = Path.Combine(Environment.SystemDirectory, "shutdown.exe"),
                args = "/l /f",
                no_window = true
            }, 15000);
            HostLog.Write($"[退出确认] 子会话内 shutdown /l /f -> ok={lr.ok} {lr.error}");
        }

        var sw = Stopwatch.StartNew();
        while (sw.ElapsedMilliseconds < 12000)
        {
            if (Confirmed(sid))
            {
                HostLog.Write($"[退出确认] 会话 {sid} 已清空（会话与进程都消失，{sw.ElapsedMilliseconds}ms）");
                _owned = null;
                return (true, "");
            }
            Thread.Sleep(300);
        }
        int still = CountProcesses(sid);
        string detail = $"会话 {(State(sid) != -1 ? "仍在" : "已消失")}，进程数 {(still < 0 ? "未知" : still.ToString())}";
        HostLog.Write($"[退出确认] 注销超时：{detail}");
        return (false, $"注销未确认：{detail}");
    }

    /// <summary>
    /// 连接前清理上次异常退出留下的子会话：只清「当前用户」的；身份不明或不是当前用户就拒绝（返回 false）。
    /// </summary>
    public static (bool ok, string msg) CleanStale(uint sid)
    {
        if (sid == 0 || sid == NoChild) return (true, "");
        if (sid == Native.CurrentSessionId()) return (false, $"子会话号 {sid} 与当前桌面相同，异常");
        string? user = UserOf(sid);
        if (string.IsNullOrEmpty(user)) return (false, $"残留子会话 {sid} 身份未知，不处理");
        if (!string.Equals(user, Environment.UserName, StringComparison.OrdinalIgnoreCase))
            return (false, $"残留子会话 {sid} 属于用户 {user}，不是当前用户，不处理");
        long logon = LogonOf(sid);
        bool r = WTSLogoffSession(0, sid, false);
        HostLog.Write($"[退出确认] 清理残留子会话 {sid}（用户 {user}，登录 {logon}）-> logoff={r} err={(r ? 0 : Marshal.GetLastWin32Error())}");
        var sw = Stopwatch.StartNew();
        while (sw.ElapsedMilliseconds < 8000)
        {
            bool gone = TryChild(out uint c) && c == NoChild && State(sid) == -1 && CountProcesses(sid) == 0;
            if (gone) return (true, "");
            Thread.Sleep(300);
        }
        return (false, $"残留子会话 {sid} 没有清掉（会话或进程仍在）");
    }
}
