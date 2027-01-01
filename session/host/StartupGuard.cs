using System.Diagnostics;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using Microsoft.Win32;

namespace SilverPalace.SessionHost;

/// <summary>
/// 子会话用当前账户登录时，Windows 会像正常登录一样把开机启动项在子会话里再跑一遍。
/// 这里在连接子会话前把启动项备份到 logs\startup_guard.json 后临时移除 / 挪走，子会话就绪（或连接失败、断开、退出）时立刻恢复；
/// 覆盖范围（参考 AzurPromilia-AutoPilot 的 StartupGuard）：
///   - 注册表：HKCU / HKLM 的 Run、RunOnce（含 HKLM WOW6432Node 的 32 位项）；
///   - 启动文件夹：当前用户「启动」和「所有用户」的公共「启动」里的文件（挪到 logs\startup_guard_files\）。
/// 备份里带 3 分钟租约（LeaseUntil）和宿主 pid；宿主异常退出没来得及恢复时，下次启动 RestorePending 兜底，
/// 也可以单独运行  SilverPalaceSessionHost.exe --restore-startup  手动恢复（带界面提示，加 --silent 只写日志）。
/// 另外：不走 Run、而是被计划任务 / UWP 启动项在登录时拉起的程序（Process Lasso、NVIDIA 更新器等），
/// 子会话就绪后按名单在子会话里清扫一遍（只结束子会话内的进程，不影响主会话里正在跑的同一个程序）。
/// </summary>
internal static class StartupGuard
{
    private static readonly (string Root, string Sub)[] Locations =
    {
        ("HKCU", @"Software\Microsoft\Windows\CurrentVersion\Run"),
        ("HKCU", @"Software\Microsoft\Windows\CurrentVersion\RunOnce"),
        ("HKLM", @"Software\Microsoft\Windows\CurrentVersion\Run"),
        ("HKLM", @"Software\Microsoft\Windows\CurrentVersion\RunOnce"),
        ("HKLM", @"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"),
        ("HKLM", @"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\RunOnce"),
    };

    // 不走 Run、但会在登录时被子会话拉起来的程序（按进程名匹配，只清子会话里的进程）
    private static readonly string[] ExtraSweep =
    {
        "ProcessLasso.exe", "bitsumsessionagent.exe", "MSIAfterburner.exe", "RTSS.exe", "RTSSHooksLoader64.exe",
        "IntelUndervolt.exe", "wscript.exe", "EpicWebHelper.exe", "nvngx_update.exe",
        "Widgets.exe", "WidgetService.exe", "CrossDeviceResume.exe"
    };

    private const int LeaseSeconds = 180; // 连接阶段最长 3 分钟：租约过期说明这次连接早已结束，备份属于残留

    private sealed class SavedValue
    {
        public string Root { get; set; } = "HKCU";      // HKCU / HKLM
        public string Key { get; set; } = "";           // 相对于根的子键路径
        public string Name { get; set; } = "";
        public bool Expand { get; set; }                // 旧字段：REG_EXPAND_SZ
        public string Kind { get; set; } = "";          // String / ExpandString / MultiString
        public string Data { get; set; } = "";
        public List<string>? Multi { get; set; }
    }

    private sealed class SavedFile
    {
        public string From { get; set; } = "";          // 原路径（启动文件夹里）
        public string Shop { get; set; } = "";          // 备份到 startup_guard_files\ 里的文件名
    }

    private sealed class Backup
    {
        public string At { get; set; } = "";
        public int Pid { get; set; }
        public string LeaseUntil { get; set; } = "";
        public List<SavedValue> Values { get; set; } = new();
        public List<SavedFile> Files { get; set; } = new();
        public List<string> Sweep { get; set; } = new();
    }

    private static readonly object Gate = new();
    private static Backup? _active;
    private static readonly List<string> SweepNames = new();

    private static string DirPath => Path.GetDirectoryName(HostLog.FilePath) ?? ".";
    private static string FilePath => Path.Combine(DirPath, "startup_guard.json");
    private static string FilesDir => Path.Combine(DirPath, "startup_guard_files");

    private static string[] StartupFolders()
    {
        var list = new List<string>();
        try { string d = Environment.GetFolderPath(Environment.SpecialFolder.Startup); if (!string.IsNullOrEmpty(d)) list.Add(d); } catch { }
        try { string d = Environment.GetFolderPath(Environment.SpecialFolder.CommonStartup); if (!string.IsNullOrEmpty(d) && !list.Contains(d, StringComparer.OrdinalIgnoreCase)) list.Add(d); } catch { }
        return list.ToArray();
    }

    /// <summary>连接子会话前调用：备份并移除 HKCU/HKLM 的 Run 项，挪走启动文件夹里的启动项。</summary>
    public static void Suppress()
    {
        lock (Gate)
        {
            try
            {
                if (_active == null && File.Exists(FilePath)) RestoreLockedCore(); // 上次没来得及恢复：先恢复再重新备份
                if (_active != null) return;
                var b = new Backup
                {
                    At = DateTime.Now.ToString("s"),
                    Pid = Environment.ProcessId,
                    LeaseUntil = DateTime.Now.AddSeconds(LeaseSeconds).ToString("s")
                };

                // 1) 先收集（不改动），注册表值
                foreach (var (root, sub) in Locations)
                {
                    try
                    {
                        using var key = OpenKey(root, sub, true);
                        if (key == null) continue;
                        foreach (var name in key.GetValueNames())
                        {
                            if (string.IsNullOrEmpty(name)) continue;
                            RegistryValueKind kind;
                            try { kind = key.GetValueKind(name); } catch { continue; }
                            if (kind == RegistryValueKind.String)
                            {
                                string data = key.GetValue(name, "", RegistryValueOptions.DoNotExpandEnvironmentNames) as string ?? "";
                                b.Values.Add(new SavedValue { Root = root, Key = sub, Name = name, Kind = "String", Data = data });
                                AddSweep(b.Sweep, data);
                            }
                            else if (kind == RegistryValueKind.ExpandString)
                            {
                                string data = key.GetValue(name, "", RegistryValueOptions.DoNotExpandEnvironmentNames) as string ?? "";
                                b.Values.Add(new SavedValue { Root = root, Key = sub, Name = name, Kind = "ExpandString", Expand = true, Data = data });
                                AddSweep(b.Sweep, data);
                            }
                            else if (kind == RegistryValueKind.MultiString)
                            {
                                var arr = key.GetValue(name, null, RegistryValueOptions.DoNotExpandEnvironmentNames) as string[] ?? Array.Empty<string>();
                                b.Values.Add(new SavedValue { Root = root, Key = sub, Name = name, Kind = "MultiString", Multi = new List<string>(arr) });
                                foreach (var s in arr) AddSweep(b.Sweep, s);
                            }
                        }
                    }
                    catch (Exception ex)
                    {
                        HostLog.Write($"启动项抑制：读取 {root}\\{sub} 失败: {ex.Message}");
                    }
                }

                // 2) 启动文件夹里的文件（跳过 desktop.ini / Thumbs.db）
                var movePlan = new List<(string From, string Shop)>();
                int idx = 0;
                foreach (var folder in StartupFolders())
                {
                    try
                    {
                        if (!Directory.Exists(folder)) continue;
                        foreach (var file in Directory.GetFiles(folder))
                        {
                            string name = Path.GetFileName(file);
                            if (name.Equals("desktop.ini", StringComparison.OrdinalIgnoreCase) || name.Equals("Thumbs.db", StringComparison.OrdinalIgnoreCase)) continue;
                            string shop = $"{idx++:D2}_{name}";
                            movePlan.Add((file, shop));
                            b.Files.Add(new SavedFile { From = file, Shop = shop });
                            AddSweep(b.Sweep, name);
                        }
                    }
                    catch (Exception ex)
                    {
                        HostLog.Write($"启动项抑制：读取启动文件夹 {folder} 失败: {ex.Message}");
                    }
                }

                // 3) 先落盘（备份先行），再动手移除
                WriteBackup(b);
                _active = b;
                SweepNames.Clear();
                SweepNames.AddRange(b.Sweep);

                int removedReg = 0, removedFile = 0;
                foreach (var sv in b.Values)
                {
                    try
                    {
                        using var key = OpenKey(sv.Root, sv.Key, true);
                        if (key == null) continue;
                        key.DeleteValue(sv.Name, false);
                        removedReg++;
                    }
                    catch (Exception ex)
                    {
                        HostLog.Write($"启动项抑制：删除 {sv.Root}\\{sv.Key}\\{sv.Name} 失败: {ex.Message}");
                    }
                }
                if (movePlan.Count > 0)
                {
                    try { Directory.CreateDirectory(FilesDir); } catch { }
                    foreach (var (from, shop) in movePlan)
                    {
                        try
                        {
                            string dst = Path.Combine(FilesDir, shop);
                            File.Move(from, dst, true);
                            removedFile++;
                        }
                        catch (Exception ex)
                        {
                            HostLog.Write($"启动项抑制：挪走 {from} 失败: {ex.Message}");
                        }
                    }
                }
                HostLog.Write($"启动项抑制：已暂存并移除 注册表启动项 {removedReg} 个（HKCU/HKLM Run/RunOnce）、启动文件夹文件 {removedFile} 个；租约至 {b.LeaseUntil}");
                if (b.Sweep.Count > 0) HostLog.Write("启动项抑制：用于子会话清扫的进程名：" + string.Join(", ", b.Sweep));
            }
            catch (Exception ex)
            {
                HostLog.Write("启动项抑制失败: " + ex.Message);
            }
        }
    }

    /// <summary>子会话就绪 / 连接失败 / 断开 / 退出时调用：把启动项写回去（幂等）。</summary>
    public static void Restore()
    {
        lock (Gate)
        {
            try
            {
                if (_active == null && !File.Exists(FilePath)) return;
                var r = RestoreLockedCore();
                if (!r.ok) HostLog.Write("启动项恢复未完成: " + r.msg);
            }
            catch (Exception ex) { HostLog.Write("启动项恢复失败: " + ex.Message); }
        }
    }

    /// <summary>宿主启动时调用：上次异常退出残留的备份在这里兜底恢复。</summary>
    public static void RestorePending()
    {
        lock (Gate)
        {
            try
            {
                if (File.Exists(FilePath) || _active != null) RestoreLockedCore();
            }
            catch (Exception ex) { HostLog.Write("启动项兜底恢复失败: " + ex.Message); }
        }
    }

    /// <summary>单独入口（--restore-startup 或卸载脚本）：恢复残留备份，返回结果文字。</summary>
    public static (bool ok, string msg) RestoreWithResult()
    {
        lock (Gate)
        {
            try
            {
                if (_active == null && !File.Exists(FilePath))
                    return (true, "没有需要恢复的启动项：启动项保护当前没有残留备份。");
                var r = RestoreLockedCore();
                if (!r.ok) return (false, r.msg);
                return (true, "已恢复启动项保护：注册表 Run 项和启动文件夹已全部写回。");
            }
            catch (Exception ex)
            {
                HostLog.Write("手动恢复启动项异常: " + ex.Message);
                return (false, "恢复失败: " + ex.Message);
            }
        }
    }

    public static bool Pending
    {
        get { lock (Gate) return _active != null || File.Exists(FilePath); }
    }

    public static string StatusText()
    {
        lock (Gate)
        {
            if (_active != null)
                return $"进行中（暂存注册表 {_active.Values.Count} 项、启动文件夹 {_active.Files.Count} 个，租约至 {_active.LeaseUntil}）";
            return File.Exists(FilePath) ? "有待恢复的备份（SilverPalaceSessionHost.exe --restore-startup）" : "未启用";
        }
    }

    /// <summary>子会话就绪后在子会话里清扫启动残留（只动 session == sid 的进程）。</summary>
    public static void Sweep(uint sid)
    {
        if (sid == 0) return;
        var names = new List<string>(ExtraSweep);
        lock (Gate)
        {
            foreach (var s in SweepNames) if (!names.Contains(s, StringComparer.OrdinalIgnoreCase)) names.Add(s);
            if (names.Count <= ExtraSweep.Length && File.Exists(FilePath))
            {
                try
                {
                    var b = JsonSerializer.Deserialize<Backup>(File.ReadAllText(FilePath, Encoding.UTF8));
                    if (b != null) foreach (var s in b.Sweep) if (!names.Contains(s, StringComparer.OrdinalIgnoreCase)) names.Add(s);
                }
                catch { }
            }
        }
        var killed = new List<string>();
        Process[] all;
        try { all = Process.GetProcesses(); } catch { return; }
        foreach (var p in all)
        {
            try
            {
                if ((uint)p.SessionId != sid) continue;
                string n = p.ProcessName + ".exe";
                if (!names.Contains(n, StringComparer.OrdinalIgnoreCase)) continue;
                p.Kill();
                killed.Add(n);
            }
            catch { }
            finally { p.Dispose(); }
        }
        if (killed.Count > 0) HostLog.Write($"子会话启动残留清扫：结束 {string.Join(", ", killed)}");
    }

    // ---------------- 内部实现 ----------------

    private static RegistryKey? OpenKey(string root, string sub, bool writable) =>
        root.Equals("HKLM", StringComparison.OrdinalIgnoreCase)
            ? Registry.LocalMachine.OpenSubKey(sub, writable)
            : Registry.CurrentUser.OpenSubKey(sub, writable);

    private static RegistryKey? CreateKey(string root, string sub) =>
        root.Equals("HKLM", StringComparison.OrdinalIgnoreCase)
            ? Registry.LocalMachine.CreateSubKey(sub)
            : Registry.CurrentUser.CreateSubKey(sub);

    private static void WriteBackup(Backup b)
    {
        Directory.CreateDirectory(DirPath);
        string tmp = FilePath + ".tmp";
        File.WriteAllText(tmp, JsonSerializer.Serialize(b, new JsonSerializerOptions { WriteIndented = true }), new UTF8Encoding(false));
        File.Move(tmp, FilePath, true);
    }

    private static (bool ok, string msg) RestoreLockedCore()
    {
        Backup? b = _active;
        if (b == null)
        {
            if (!File.Exists(FilePath)) return (true, "");
            try { b = JsonSerializer.Deserialize<Backup>(File.ReadAllText(FilePath, Encoding.UTF8)); }
            catch (Exception ex) { return (false, "读取启动项备份失败: " + ex.Message); }
            if (b == null) return (true, "");
        }

        int regBack = 0, fileBack = 0;
        var remainValues = new List<SavedValue>();
        var remainFiles = new List<SavedFile>();
        foreach (var sv in b.Values)
        {
            try
            {
                using var key = CreateKey(sv.Root, sv.Key) ?? throw new InvalidOperationException("无法打开注册表键 " + sv.Key);
                if (sv.Multi != null || sv.Kind == "MultiString")
                    key.SetValue(sv.Name, sv.Multi?.ToArray() ?? Array.Empty<string>(), RegistryValueKind.MultiString);
                else if (sv.Expand || sv.Kind == "ExpandString")
                    key.SetValue(sv.Name, sv.Data, RegistryValueKind.ExpandString);
                else
                    key.SetValue(sv.Name, sv.Data, RegistryValueKind.String);
                regBack++;
            }
            catch (Exception ex)
            {
                remainValues.Add(sv);
                HostLog.Write($"启动项恢复：写回 {sv.Root}\\{sv.Key}\\{sv.Name} 失败: {ex.Message}");
            }
        }
        foreach (var f in b.Files)
        {
            try
            {
                if (File.Exists(f.From)) continue; // 原位置已经有同名文件了
                string src = Path.Combine(FilesDir, Path.GetFileName(f.Shop));
                if (!File.Exists(src)) { remainFiles.Add(f); HostLog.Write($"启动项恢复：备份文件缺失 {f.From}"); continue; }
                Directory.CreateDirectory(Path.GetDirectoryName(f.From)!);
                File.Move(src, f.From);
                fileBack++;
            }
            catch (Exception ex)
            {
                remainFiles.Add(f);
                HostLog.Write($"启动项恢复：移回 {f.From} 失败: {ex.Message}");
            }
        }

        if (remainValues.Count > 0 || remainFiles.Count > 0)
        {
            b.Values = remainValues;
            b.Files = remainFiles;
            b.Pid = 0;
            try { WriteBackup(b); } catch { }
            _active = null;
            string msg = $"部分恢复失败：注册表剩 {remainValues.Count} 项、启动文件夹剩 {remainFiles.Count} 个未写回（备份保留，可再运行 --restore-startup 重试）";
            HostLog.Write("启动项恢复：" + msg);
            return (false, msg);
        }

        _active = null;
        try { File.Delete(FilePath); } catch { }
        try
        {
            if (Directory.Exists(FilesDir) && Directory.GetFiles(FilesDir).Length == 0 && Directory.GetDirectories(FilesDir).Length == 0)
                Directory.Delete(FilesDir, true);
        }
        catch { }
        if (regBack > 0 || fileBack > 0)
            HostLog.Write($"启动项恢复：已写回 注册表启动项 {regBack} 项、启动文件夹文件 {fileBack} 个");
        return (true, "");
    }

    private static void AddSweep(List<string> sweep, string cmd)
    {
        string exe = ExeName(cmd ?? "");
        if (exe.Length > 0 && !sweep.Contains(exe, StringComparer.OrdinalIgnoreCase)) sweep.Add(exe);
    }

    private static string ExeName(string cmd)
    {
        cmd = cmd.Trim();
        if (cmd.Length == 0) return "";
        try
        {
            var m = Regex.Match(cmd, "^\\s*\"([^\"]+)\"|^\\s*(.+?\\.exe)", RegexOptions.IgnoreCase);
            string path = m.Success ? (m.Groups[1].Success ? m.Groups[1].Value : m.Groups[2].Value) : cmd;
            return Path.GetFileName(path);
        }
        catch { return ""; }
    }
}
