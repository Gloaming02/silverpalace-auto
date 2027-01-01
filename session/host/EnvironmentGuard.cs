using System.Diagnostics;
using System.Runtime.InteropServices;
using Microsoft.Win32;

namespace SilverPalace.SessionHost;

internal sealed class EnvironmentResult
{
    public bool Ok;
    public string Error = "";
    public bool Admin;
    public bool ChildSessionsEnabled;
    public bool TermServiceRunning;
    public bool ScheduleRunning;

    public string Summary =>
        $"管理员={(Admin ? 1 : 0)} 系统子会话={(ChildSessionsEnabled ? 1 : 0)} TermService={(TermServiceRunning ? 1 : 0)} Schedule={(ScheduleRunning ? 1 : 0)}";
}

/// <summary>
/// 连接原生子会话前的环境准备（只需要做一次，值都保存在系统里）：
///   1. 打开 Windows「子会话」开关（WTSEnableChildSessions）
///   2. 组策略 bEnumerateHWBeforeSW=1：让子会话优先用硬件 GPU（同 AzurPromilia-AutoPilot）
///   3. 确保 TermService / Schedule 服务在运行（子会话依赖 Terminal Services；跨会话启动用计划任务）
/// 改动过的原值记在 HKLM\SOFTWARE\SilverPalaceAuto，卸载脚本据此还原。
/// </summary>
internal static class EnvironmentGuard
{
    public const string BackupKey = @"SOFTWARE\SilverPalaceAuto";
    private const string TsPolicyKey = @"SOFTWARE\Policies\Microsoft\Windows NT\Terminal Services";

    public static EnvironmentResult Ensure()
    {
        var r = new EnvironmentResult { Admin = Native.IsAdmin() };
        if (!r.Admin)
        {
            r.Error = "需要管理员权限";
            return r;
        }

        // 1) 系统子会话开关
        try
        {
            bool queryOk = Native.WTSIsChildSessionsEnabled(out bool en);
            HostLog.Write($"WTSIsChildSessionsEnabled -> {queryOk} {en} err={(queryOk ? 0 : Marshal.GetLastWin32Error())}");
            if (!en)
            {
                using (var bk = Registry.LocalMachine.CreateSubKey(BackupKey))
                {
                    if (bk.GetValue("ChildSessionsOriginal") == null)
                        bk.SetValue("ChildSessionsOriginal", 0, RegistryValueKind.DWord);
                }
                bool ok = Native.WTSEnableChildSessions(true);
                int err = Marshal.GetLastWin32Error();
                Native.WTSIsChildSessionsEnabled(out en);
                HostLog.Write($"WTSEnableChildSessions(true) -> {ok} err={err} now={en}");
                if (!ok || !en) r.Error = $"开启系统子会话失败（err={err}）";
            }
            r.ChildSessionsEnabled = en;
        }
        catch (Exception ex)
        {
            r.Error = "开启系统子会话异常: " + ex.Message;
        }

        // 2) 子会话优先使用硬件 GPU
        try
        {
            using var pol = Registry.LocalMachine.CreateSubKey(TsPolicyKey);
            object? cur = pol.GetValue("bEnumerateHWBeforeSW");
            int curVal = cur is int i ? i : -1;
            if (curVal != 1)
            {
                using var bk = Registry.LocalMachine.CreateSubKey(BackupKey);
                if (bk.GetValue("GpuPolicyOriginal") == null)
                    bk.SetValue("GpuPolicyOriginal", curVal, RegistryValueKind.DWord);
                pol.SetValue("bEnumerateHWBeforeSW", 1, RegistryValueKind.DWord);
                HostLog.Write($"已设置 bEnumerateHWBeforeSW=1（原值 {curVal}）");
            }
        }
        catch (Exception ex)
        {
            HostLog.Write("设置 GPU 策略失败（忽略）: " + ex.Message);
        }

        // 3) 依赖的服务
        r.TermServiceRunning = EnsureService("TermService", "demand");
        r.ScheduleRunning = EnsureService("Schedule", "auto");
        if (!r.TermServiceRunning && r.Error.Length == 0) r.Error = "TermService 服务没有运行";
        if (!r.ScheduleRunning && r.Error.Length == 0) r.Error = "Schedule 服务没有运行";

        r.Ok = r.Admin && r.ChildSessionsEnabled && r.TermServiceRunning && r.ScheduleRunning;
        return r;
    }

    private static bool EnsureService(string name, string wantedStart)
    {
        if (Native.ServiceRunning(name)) return true;
        try
        {
            HostLog.Write($"服务 {name} 未运行，尝试启动");
            int st = Native.ServiceStartType(name);
            HostLog.Write($"服务 {name} 启动类型={st}");
            if (st == 4) // 已禁用：先改为 手动/自动，并记下原值供卸载还原
            {
                using (var bk = Registry.LocalMachine.CreateSubKey(BackupKey))
                {
                    if (bk.GetValue("SvcStart_" + name) == null)
                        bk.SetValue("SvcStart_" + name, st, RegistryValueKind.DWord);
                }
                var cfg = Native.RunTool("sc.exe", "config", name, "start=", wantedStart);
                HostLog.Write($"sc config {name} start= {wantedStart} rc={cfg.rc} {cfg.stdout} {cfg.stderr}");
            }
            var start = Native.RunTool("sc.exe", "start", name);
            HostLog.Write($"sc start {name} rc={start.rc} {Short(start.stdout)} {Short(start.stderr)}");
            var sw = Stopwatch.StartNew();
            while (sw.ElapsedMilliseconds < 12000)
            {
                if (Native.ServiceRunning(name)) return true;
                Thread.Sleep(500);
            }
            return false;
        }
        catch (Exception ex)
        {
            HostLog.Write($"启动服务 {name} 失败: {ex.Message}");
            return false;
        }
    }

    private static string Short(string s)
    {
        s = s.Replace("\r", " ").Replace("\n", " ").Trim();
        return s.Length > 200 ? s[..200] : s;
    }
}