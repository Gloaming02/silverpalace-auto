using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;

namespace SilverPalace.SessionHost;

/// <summary>控制口 launch 请求：在子会话里启动一个进程。</summary>
internal sealed class LaunchRequest
{
    public string exe { get; set; } = "";
    public string args { get; set; } = "";
    public string cwd { get; set; } = "";
    public bool no_window { get; set; } = true;
}

internal sealed class LaunchJob
{
    public uint sid { get; set; }
    public string exe { get; set; } = "";
    public string args { get; set; } = "";
    public string cwd { get; set; } = "";
    public bool no_window { get; set; } = true;
    public string result { get; set; } = "";
}

/// <summary>
/// 在子会话里启动进程：
///   宿主是普通管理员进程，没有 SeTcbPrivilege，不能直接改令牌会话号；
///   于是建一个一次性 SYSTEM 计划任务（--launch-worker），由它用 WTSQueryUserToken(子会话号)
///   拿到当前用户在该会话的令牌，再 CreateProcessAsUser 到子会话的默认桌面。
///   做法同 AzurPromilia-AutoPilot 的 launch-task-worker。
/// </summary>
internal static class SessionLauncher
{
    private static int _seq;
    private static string _tempDir = "";

    public static string TempDir => _tempDir.Length > 0 ? _tempDir : (_tempDir = Path.Combine(Path.GetDirectoryName(HostLog.FilePath) ?? Path.GetTempPath(), "launch"));

    public static (bool ok, int pid, string error) LaunchInSession(uint sid, LaunchRequest req, int timeoutMs = 45000)
    {
        if (sid == 0) return (false, 0, "子会话未连接");
        if (string.IsNullOrWhiteSpace(req.exe)) return (false, 0, "exe 为空");
        string jobPath = "", resPath = "", taskName = "";
        try
        {
            Directory.CreateDirectory(TempDir);
            string id = $"{Environment.ProcessId}_{DateTime.Now:HHmmss}_{Interlocked.Increment(ref _seq)}";
            jobPath = Path.Combine(TempDir, $"job_{id}.json");
            resPath = Path.Combine(TempDir, $"job_{id}.result.json");
            var job = new LaunchJob { sid = sid, exe = req.exe, args = req.args ?? "", cwd = req.cwd ?? "", no_window = req.no_window, result = resPath };
            File.WriteAllText(jobPath, JsonSerializer.Serialize(job), new UTF8Encoding(false));
            taskName = "SilverPalaceHostLaunch-" + id;
            string exe = Environment.ProcessPath ?? Application.ExecutablePath;
            string tr = $"\"{exe}\" --launch-worker \"{jobPath}\"";
            string st = DateTime.Now.AddMinutes(3).ToString("HH:mm");

            var (rc, o, e) = Native.RunTool("schtasks.exe", "/Create", "/TN", taskName, "/TR", tr, "/SC", "ONCE", "/ST", st, "/RU", "SYSTEM", "/RL", "HIGHEST", "/F");
            if (rc != 0)
            {
                var ss = Native.RunTool("sc.exe", "start", "Schedule");
                HostLog.Write($"计划任务创建失败，尝试启动 Schedule 服务 rc={ss.rc} {ss.stdout} {ss.stderr}");
                (rc, o, e) = Native.RunTool("schtasks.exe", "/Create", "/TN", taskName, "/TR", tr, "/SC", "ONCE", "/ST", st, "/RU", "SYSTEM", "/RL", "HIGHEST", "/F");
            }
            if (rc != 0)
            {
                return (false, 0, "创建启动任务失败: " + Short(e + " " + o));
            }
            var (rc2, o2, e2) = Native.RunTool("schtasks.exe", "/Run", "/TN", taskName);
            if (rc2 != 0) return (false, 0, "运行启动任务失败: " + Short(e2 + " " + o2));

            var sw = Stopwatch.StartNew();
            while (sw.ElapsedMilliseconds < timeoutMs)
            {
                if (File.Exists(resPath))
                {
                    try
                    {
                        using var doc = JsonDocument.Parse(File.ReadAllText(resPath));
                        var root = doc.RootElement;
                        bool ok = root.TryGetProperty("ok", out var okEl) && okEl.GetBoolean();
                        if (ok)
                        {
                            int launchedPid = root.TryGetProperty("pid", out var pidEl) ? pidEl.GetInt32() : 0;
                            HostLog.Write($"子会话 {sid} 启动 {Path.GetFileName(req.exe)} -> pid={launchedPid}");
                            return (true, launchedPid, "");
                        }
                        string err = root.TryGetProperty("error", out var errEl) ? errEl.GetString() ?? "启动失败" : "启动失败";
                        return (false, 0, err);
                    }
                    catch (IOException) { }
                    catch (JsonException) { }
                }
                Thread.Sleep(200);
            }
            return (false, 0, "等待子会话启动结果超时");
        }
        catch (Exception ex)
        {
            return (false, 0, ex.Message);
        }
        finally
        {
            if (taskName.Length > 0) Native.RunTool("schtasks.exe", "/Delete", "/TN", taskName, "/F");
            try { if (jobPath.Length > 0 && File.Exists(jobPath)) File.Delete(jobPath); } catch { }
            try { if (resPath.Length > 0 && File.Exists(resPath)) File.Delete(resPath); } catch { }
        }
    }

    /// <summary>SYSTEM 计划任务入口：host.exe --launch-worker &lt;job.json&gt;。</summary>
    public static int RunWorker(string jobPath)
    {
        string resPath = Path.ChangeExtension(jobPath, ".result.json");
        try
        {
            var job = JsonSerializer.Deserialize<LaunchJob>(File.ReadAllText(jobPath))!;
            if (!string.IsNullOrEmpty(job.result)) resPath = job.result;
            HostLog.Write($"[worker] sid={job.sid} exe={job.exe} 当前会话={Native.CurrentSessionId()}");
            string source = "WTSQueryUserToken";
            if (!Native.WTSQueryUserToken(job.sid, out IntPtr token))
            {
                int err1 = Marshal.GetLastWin32Error();
                HostLog.Write($"[worker] WTSQueryUserToken 失败 err={err1}，改用会话内进程令牌");
                token = Native.TokenFromSessionProcess(job.sid);
                source = "session-token";
                if (token == IntPtr.Zero) throw new Win32Exception(err1, $"无法取得子会话 {job.sid} 的用户令牌（err={err1}）");
            }
            IntPtr elevated = Native.PreferElevatedToken(token);
            if (elevated != IntPtr.Zero && elevated != token)
            {
                token = elevated;
                source += "+elevated";
            }
            uint pid = Native.LaunchWithToken(token, job.exe, job.args, job.cwd, job.no_window, out int err);
            if (pid == 0) throw new Win32Exception(err, $"CreateProcessAsUser 失败：{new Win32Exception(err).Message}（err={err}）");
            File.WriteAllText(resPath, JsonSerializer.Serialize(new { ok = true, pid, source }), new UTF8Encoding(false));
            HostLog.Write($"[worker] 成功 pid={pid} 来源={source}");
            return 0;
        }
        catch (Exception ex)
        {
            HostLog.Write("[worker] 失败: " + ex.Message);
            try { File.WriteAllText(resPath, JsonSerializer.Serialize(new { ok = false, error = ex.Message }), new UTF8Encoding(false)); } catch { }
            return 1;
        }
    }

    private static string Short(string s)
    {
        s = s.Replace("\r", " ").Replace("\n", " ").Trim();
        return s.Length > 300 ? s[..300] : s;
    }
}