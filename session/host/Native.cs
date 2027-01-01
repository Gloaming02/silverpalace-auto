using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;

namespace SilverPalace.SessionHost;

/// <summary>Win32 / WTS 原生调用：系统子会话、会话枚举、用户令牌与跨会话启动进程。</summary>
internal static class Native
{
    // ---------- wtsapi32 ----------

    [DllImport("wtsapi32.dll", SetLastError = true)]
    public static extern bool WTSIsChildSessionsEnabled(out bool enabled);

    [DllImport("wtsapi32.dll", SetLastError = true)]
    public static extern bool WTSEnableChildSessions(bool enabled);

    [DllImport("wtsapi32.dll", SetLastError = true)]
    public static extern bool WTSGetChildSessionId(out uint id);

    [DllImport("wtsapi32.dll", SetLastError = true)]
    public static extern bool WTSQueryUserToken(uint sessionId, out IntPtr token);

    [DllImport("wtsapi32.dll", SetLastError = true)]
    public static extern bool WTSLogoffSession(IntPtr server, uint sessionId, bool wait);

    [DllImport("wtsapi32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern bool WTSEnumerateSessionsW(IntPtr server, int reserved, int version, out IntPtr info, out int count);

    [DllImport("wtsapi32.dll")]
    private static extern void WTSFreeMemory(IntPtr memory);

    [StructLayout(LayoutKind.Sequential)]
    private struct WTS_SESSION_INFO
    {
        public uint SessionId;
        public IntPtr pWinStationName;
        public int State;
    }

    public sealed record SessionBrief(uint Id, string WinStation, int State);

    public static List<SessionBrief> ListSessions()
    {
        var list = new List<SessionBrief>();
        if (!WTSEnumerateSessionsW(IntPtr.Zero, 0, 1, out IntPtr p, out int count)) return list;
        try
        {
            int size = Marshal.SizeOf<WTS_SESSION_INFO>();
            for (int i = 0; i < count; i++)
            {
                var s = Marshal.PtrToStructure<WTS_SESSION_INFO>(p + i * size);
                string w = s.pWinStationName != IntPtr.Zero ? Marshal.PtrToStringUni(s.pWinStationName) ?? "" : "";
                list.Add(new SessionBrief(s.SessionId, w, s.State));
            }
        }
        finally { WTSFreeMemory(p); }
        return list;
    }

    public static bool SessionExists(uint sessionId)
    {
        foreach (var s in ListSessions())
            if (s.Id == sessionId) return true;
        return false;
    }

    /// <summary>当前登录用户的会话（= 控制台会话 / 本进程所在会话）。</summary>
    public static uint CurrentSessionId()
    {
        ProcessIdToSessionId(GetCurrentProcessId(), out uint sid);
        return sid;
    }

    /// <summary>本机是否已有子会话（WTSGetChildSessionId 返回有效会话号）。</summary>
    public static bool TryGetChildSessionId(out uint sid)
    {
        sid = 0;
        if (!WTSGetChildSessionId(out uint id)) return false;
        if (id == 0 || id == 0xFFFFFFFF) return false;
        sid = id;
        return true;
    }

    /// <summary>子会话里是否已经有桌面外壳 explorer.exe（表示桌面已可用）。</summary>
    public static bool SessionHasShell(uint sessionId)
    {
        foreach (var p in Process.GetProcesses())
        {
            try
            {
                if ((uint)p.SessionId == sessionId && p.ProcessName.Equals("explorer", StringComparison.OrdinalIgnoreCase)) return true;
            }
            catch { }
            finally { p.Dispose(); }
        }
        return false;
    }

    public static bool IsAdmin()
    {
        try
        {
            using var id = System.Security.Principal.WindowsIdentity.GetCurrent();
            return new System.Security.Principal.WindowsPrincipal(id).IsInRole(System.Security.Principal.WindowsBuiltInRole.Administrator);
        }
        catch { return false; }
    }

    // ---------- 内核 / 令牌 ----------

    public const uint PROCESS_QUERY_LIMITED_INFORMATION = 0x1000;
    public const uint TOKEN_ASSIGN_PRIMARY = 0x0001;
    public const uint TOKEN_DUPLICATE = 0x0002;
    public const uint TOKEN_QUERY = 0x0008;
    public const uint TOKEN_ADJUST_PRIVILEGES = 0x0020;
    public const uint MAXIMUM_ALLOWED = 0x02000000;
    public const int SecurityImpersonation = 2;
    public const int TokenPrimary = 1;
    public const uint CREATE_UNICODE_ENVIRONMENT = 0x00000400;
    public const uint CREATE_NO_WINDOW = 0x08000000;

    [StructLayout(LayoutKind.Sequential)]
    public struct LUID { public uint LowPart; public int HighPart; }

    [StructLayout(LayoutKind.Sequential)]
    public struct TOKEN_PRIVILEGES { public uint PrivilegeCount; public LUID Luid; public uint Attributes; }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    public struct STARTUPINFO
    {
        public int cb;
        public IntPtr lpReserved;
        public IntPtr lpDesktop;
        public IntPtr lpTitle;
        public int dwX, dwY, dwXSize, dwYSize, dwXCountChars, dwYCountChars, dwFillAttribute, dwFlags;
        public short wShowWindow, cbReserved2;
        public IntPtr lpReserved2;
        public IntPtr hStdInput, hStdOutput, hStdError;
    }

    [StructLayout(LayoutKind.Sequential)]
    public struct PROCESS_INFORMATION
    {
        public IntPtr hProcess;
        public IntPtr hThread;
        public uint dwProcessId;
        public uint dwThreadId;
    }

    [DllImport("kernel32.dll")] public static extern IntPtr GetCurrentProcess();
    [DllImport("kernel32.dll")] public static extern uint GetCurrentProcessId();
    [DllImport("kernel32.dll", SetLastError = true)] public static extern IntPtr OpenProcess(uint access, bool inherit, uint pid);
    [DllImport("kernel32.dll", SetLastError = true)] public static extern bool CloseHandle(IntPtr h);
    [DllImport("kernel32.dll", SetLastError = true)] public static extern bool ProcessIdToSessionId(uint pid, out uint sid);

    [DllImport("advapi32.dll", SetLastError = true)]
    public static extern bool OpenProcessToken(IntPtr process, uint access, out IntPtr token);

    [DllImport("advapi32.dll", SetLastError = true)]
    public static extern bool DuplicateTokenEx(IntPtr existing, uint access, IntPtr tokenAttributes, int impersonationLevel, int tokenType, out IntPtr newToken);

    [DllImport("advapi32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern bool LookupPrivilegeValueW(string? system, string name, out LUID luid);

    [DllImport("advapi32.dll", SetLastError = true)]
    private static extern bool AdjustTokenPrivileges(IntPtr token, bool disableAll, ref TOKEN_PRIVILEGES newState, int bufferLength, IntPtr previousState, IntPtr returnLength);

    [DllImport("advapi32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    public static extern bool CreateProcessAsUserW(IntPtr token, string? applicationName, StringBuilder commandLine,
        IntPtr processAttributes, IntPtr threadAttributes, bool inheritHandles, uint creationFlags, IntPtr environment,
        string? currentDirectory, ref STARTUPINFO startupInfo, out PROCESS_INFORMATION processInformation);

    [DllImport("userenv.dll", SetLastError = true)]
    public static extern bool CreateEnvironmentBlock(out IntPtr environment, IntPtr token, bool inherit);

    [DllImport("userenv.dll", SetLastError = true)]
    public static extern bool DestroyEnvironmentBlock(IntPtr environment);

    // ---------- UAC 令牌（子会话里弹不出 UAC 提权，改用同一用户的已提权令牌） ----------

    public const int TokenLinkedToken = 19;
    public const int TokenElevation = 20;

    [StructLayout(LayoutKind.Sequential)]
    public struct TOKEN_LINKED_TOKEN { public IntPtr LinkedToken; }

    [StructLayout(LayoutKind.Sequential)]
    public struct TOKEN_ELEVATION { public uint TokenIsElevated; }

    [DllImport("advapi32.dll", SetLastError = true)]
    private static extern bool GetTokenInformation(IntPtr token, int infoClass, out TOKEN_LINKED_TOKEN info, int length, out int returnLength);

    [DllImport("advapi32.dll", SetLastError = true)]
    private static extern bool GetTokenInformation(IntPtr token, int infoClass, out TOKEN_ELEVATION info, int length, out int returnLength);

    /// <summary>
    /// 普通管理员账户在子会话里拿到的是 UAC 筛选令牌（中完整性）；游戏启动器会 ShellExecuteEx("runas")
    /// 提权，而子会话里 UAC 不可用会报「不支持该请求」。所以启动子会话进程前换成同一用户的完整（已提权）令牌。
    /// 已经提权或取不到时原样返回 / 返回 0。
    /// </summary>
    public static IntPtr PreferElevatedToken(IntPtr token)
    {
        if (token == IntPtr.Zero) return IntPtr.Zero;
        if (GetTokenInformation(token, TokenElevation, out TOKEN_ELEVATION el, Marshal.SizeOf<TOKEN_ELEVATION>(), out _) && el.TokenIsElevated != 0)
            return token;
        if (GetTokenInformation(token, TokenLinkedToken, out TOKEN_LINKED_TOKEN linked, Marshal.SizeOf<TOKEN_LINKED_TOKEN>(), out _) && linked.LinkedToken != IntPtr.Zero)
            return linked.LinkedToken;
        return IntPtr.Zero;
    }

    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    public static extern IntPtr ShellExecuteW(IntPtr hwnd, string verb, string file, string? parameters, string? directory, int showCmd);

    public static bool EnablePrivilege(string name)
    {
        if (!OpenProcessToken(GetCurrentProcess(), TOKEN_ADJUST_PRIVILEGES | TOKEN_QUERY, out IntPtr token)) return false;
        try
        {
            if (!LookupPrivilegeValueW(null, name, out LUID luid)) return false;
            var tp = new TOKEN_PRIVILEGES { PrivilegeCount = 1, Luid = luid, Attributes = 2 };
            bool ok = AdjustTokenPrivileges(token, false, ref tp, 0, IntPtr.Zero, IntPtr.Zero);
            return ok && Marshal.GetLastWin32Error() == 0;
        }
        finally { CloseHandle(token); }
    }

    /// <summary>从目标会话里的已有进程（explorer 等）复制一份主令牌，作为 WTSQueryUserToken 失败时的后备。</summary>
    public static IntPtr TokenFromSessionProcess(uint sessionId)
    {
        EnablePrivilege("SeDebugPrivilege");
        foreach (var p in Process.GetProcesses())
        {
            try
            {
                if ((uint)p.SessionId != sessionId) continue;
                string n = p.ProcessName.ToLowerInvariant();
                if (n != "explorer" && n != "sihost" && n != "winlogon") continue;
                IntPtr h = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, (uint)p.Id);
                if (h == IntPtr.Zero) continue;
                try
                {
                    if (!OpenProcessToken(h, TOKEN_DUPLICATE | TOKEN_ASSIGN_PRIMARY | TOKEN_QUERY, out IntPtr tok)) continue;
                    try
                    {
                        if (DuplicateTokenEx(tok, MAXIMUM_ALLOWED, IntPtr.Zero, SecurityImpersonation, TokenPrimary, out IntPtr primary)) return primary;
                    }
                    finally { if (tok != IntPtr.Zero) CloseHandle(tok); }
                }
                finally { CloseHandle(h); }
            }
            catch { }
            finally { p.Dispose(); }
        }
        return IntPtr.Zero;
    }

    /// <summary>以给定令牌在它所属会话的默认桌面上启动进程。</summary>
    public static (int rc, string stdout, string stderr) RunTool(string exe, params string[] args)
    {
        try
        {
            var psi = new ProcessStartInfo(exe)
            {
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true
            };
            foreach (var a in args) psi.ArgumentList.Add(a);
            using var p = Process.Start(psi)!;
            string o = p.StandardOutput.ReadToEnd();
            string e = p.StandardError.ReadToEnd();
            p.WaitForExit(20000);
            return (p.ExitCode, o.Trim(), e.Trim());
        }
        catch (Exception ex)
        {
            return (-1, "", ex.Message);
        }
    }

    /// <summary>sc.exe query：服务是否正在运行。</summary>
    public static bool ServiceRunning(string name)
    {
        var r = RunTool("sc.exe", "query", name);
        // 英文/中文系统都会带 "RUNNING" 状态码 4
        if (r.rc != 0) return false;
        return r.stdout.Contains("RUNNING", StringComparison.OrdinalIgnoreCase) || r.stdout.Contains("4  ", StringComparison.Ordinal);
    }

    /// <summary>sc.exe qc 的 START_TYPE 数值：2=自动 3=手动 4=禁用（0/1 为旧式，按原值处理）。</summary>
    public static int ServiceStartType(string name)
    {
        var r = RunTool("sc.exe", "qc", name);
        if (r.rc != 0) return -1;
        foreach (var line in r.stdout.Split('\n'))
        {
            if (!line.Contains("START_TYPE", StringComparison.OrdinalIgnoreCase)) continue;
            var parts = line.Split(new[] { ' ', '\t', ':' }, StringSplitOptions.RemoveEmptyEntries);
            for (int i = 0; i < parts.Length - 1; i++)
            {
                if (parts[i].Equals("START_TYPE", StringComparison.OrdinalIgnoreCase) && int.TryParse(parts[i + 1], out int v)) return v;
                // 中文系统：START_TYPE 后面可能直接跟数值
                if (int.TryParse(parts[i], out int v2) && i >= 2) return v2;
            }
            // 退化：找该行里第一个 0-4 的独立数字
            var m = System.Text.RegularExpressions.Regex.Match(line, @"\b([0-4])\b");
            if (m.Success) return int.Parse(m.Groups[1].Value);
        }
        return -1;
    }

    public static uint LaunchWithToken(IntPtr token, string exe, string args, string cwd, bool noWindow, out int lastErr)
    {
        IntPtr env = IntPtr.Zero;
        bool hasEnv = CreateEnvironmentBlock(out env, token, false);
        var si = new STARTUPINFO();
        si.cb = Marshal.SizeOf<STARTUPINFO>();
        si.lpDesktop = Marshal.StringToHGlobalUni("winsta0\\default");
        try
        {
            var cmd = new StringBuilder("\"" + exe + "\"" + (string.IsNullOrEmpty(args) ? "" : " " + args));
            uint flags = CREATE_UNICODE_ENVIRONMENT | (noWindow ? CREATE_NO_WINDOW : 0);
            bool ok = CreateProcessAsUserW(token, null, cmd, IntPtr.Zero, IntPtr.Zero, false, flags,
                hasEnv ? env : IntPtr.Zero, string.IsNullOrEmpty(cwd) ? null : cwd, ref si, out var pi);
            lastErr = ok ? 0 : Marshal.GetLastWin32Error();
            if (!ok) return 0;
            CloseHandle(pi.hThread);
            CloseHandle(pi.hProcess);
            return pi.dwProcessId;
        }
        finally
        {
            if (si.lpDesktop != IntPtr.Zero) Marshal.FreeHGlobal(si.lpDesktop);
            if (hasEnv) DestroyEnvironmentBlock(env);
        }
    }
}