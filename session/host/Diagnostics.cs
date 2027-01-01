using System.Diagnostics;

namespace SilverPalace.SessionHost;

internal enum SessionStage { Start = 0, Check, Guard, Connect, RdpConnected, Logon, Logoff, Ready, Disconnect, Closed, Failed }

/// <summary>
/// 阶段化启动诊断（参考 AzurPromilia-AutoPilot 的 SessionStartup）：
/// 记录连接/退出的每个阶段时间点、RDP 事件与登录错误码；写入宿主日志（[阶段] / [诊断] 行），
/// 并随 status 的 diag 字段返回（stage / ms / timeline / failure / error / rdp_*），便于判断卡在哪一步。
/// </summary>
internal static class Diagnostics
{
    private static readonly object Gate = new();
    private static readonly Stopwatch Clock = new();
    private static readonly List<string> Steps = new();
    private static SessionStage _stage = SessionStage.Start;
    private static string _failure = "";
    private static string _lastError = "";
    private static string _rdpDisconnect = "";
    private static string _rdpFatal = "";
    private static string _logonError = "";

    public static void Reset()
    {
        lock (Gate)
        {
            Clock.Restart();
            Steps.Clear();
            Steps.Add("Start@0ms");
            _stage = SessionStage.Start;
            _failure = _lastError = _rdpDisconnect = _rdpFatal = _logonError = "";
        }
    }

    public static void Advance(SessionStage stage)
    {
        long ms;
        lock (Gate)
        {
            if (!Clock.IsRunning || stage <= _stage) return;
            ms = Clock.ElapsedMilliseconds;
            Steps.Add($"{stage}@{ms}ms");
            _stage = stage;
        }
        HostLog.Write($"[阶段] {stage} +{ms}ms");
    }

    public static void Note(string label)
    {
        lock (Gate)
        {
            if (Clock.IsRunning) Steps.Add($"{label}@{Clock.ElapsedMilliseconds}ms");
        }
    }

    public static void Fail(string key, string human)
    {
        lock (Gate)
        {
            _failure = key;
            _lastError = human;
            if (Clock.IsRunning) Steps.Add($"Fail:{key}@{Clock.ElapsedMilliseconds}ms");
        }
        HostLog.Write($"[诊断] 失败 {key}: {human}");
    }

    public static void ClearFailure()
    {
        lock (Gate) { _failure = ""; _lastError = ""; }
    }

    public static void RdpDisconnected(int reason)
    {
        string text = DisconnectText(reason);
        lock (Gate)
        {
            _rdpDisconnect = $"0x{reason:X} ({reason}) {text}";
            if (Clock.IsRunning) Steps.Add($"RDP.disconnect={reason}@{Clock.ElapsedMilliseconds}ms");
        }
        HostLog.Write($"[诊断] RDP 断开 code={reason}（{text}）");
    }

    public static void RdpFatal(int code)
    {
        lock (Gate)
        {
            _rdpFatal = $"0x{code:X8}";
            if (Clock.IsRunning) Steps.Add($"RDP.fatal=0x{code:X8}@{Clock.ElapsedMilliseconds}ms");
        }
        HostLog.Write($"[诊断] RDP 致命错误 code=0x{code:X8}（{FatalText(code)}）");
    }

    public static void LogonError(int code)
    {
        string text = LogonText(code);
        lock (Gate)
        {
            _logonError = $"0x{code:X8} ({code}) {text}";
            if (Clock.IsRunning) Steps.Add($"RDP.logonError={code}@{Clock.ElapsedMilliseconds}ms");
        }
        HostLog.Write($"[诊断] RDP 登录事件 code=0x{code:X8}（{code}，{text}）");
    }

    public static string DisconnectText(int reason) => reason switch
    {
        0 => "无附加信息",
        1 => "本地主动断开",
        2 => "远端/服务端断开",
        3 => "被另一个连接接管",
        _ => reason < 0x100 ? "其它断开原因" : "扩展断开码"
    };

    public static string LogonText(int code) => code switch
    {
        0 => "无错误",
        1 => "凭据过期或需要重新认证",
        2 => "登录失败",
        -1 or -6 => "登录被拒绝",
        unchecked((int)0xC000006D) => "用户名或密码错误",
        unchecked((int)0xC0000064) => "用户名不存在",
        unchecked((int)0xC000006E) => "账户限制（策略不允许登录）",
        unchecked((int)0xC0000072) => "账户已被禁用",
        unchecked((int)0xC0000224) => "密码已过期，需要修改",
        unchecked((int)0xC0000193) => "账户已过期",
        unchecked((int)0xC000006F) => "登录时间受限",
        unchecked((int)0xC0000070) => "工作站限制",
        unchecked((int)0xC000015B) => "登录类型不被允许",
        _ => "其它登录错误"
    };

    public static string FatalText(int code) => code switch
    {
        0 => "无错误",
        _ => "RDP 控件报错（看宿主日志里的前后行）"
    };

    public static object Snapshot()
    {
        lock (Gate)
        {
            return new
            {
                stage = _stage.ToString(),
                ms = Clock.ElapsedMilliseconds,
                timeline = string.Join(" > ", Steps),
                failure = _failure,
                error = _lastError,
                rdp_disconnect = _rdpDisconnect,
                rdp_fatal = _rdpFatal,
                logon_error = _logonError
            };
        }
    }
}
