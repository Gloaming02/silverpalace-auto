"""bg_launcher.py — 子会话自动启动链（给 bootstrap.ps1 / 登录自启用）

顺序：
  1. 游戏窗口不在 → 跑 launch_game.py（开启动器 → OCR 点「开始游戏」→ 等窗口）
  2. 导航：竞秘（card）→ goto_scarlet.py（红藤秘弈角色页）
           咖啡（coffee / fast / fast3）→ goto_coffee.py --tab daily（日常营业页签）
           咖啡（peak）→ goto_coffee.py --tab peak（峰值营业页签）
  3. 起 bg.py run <job>（等窗口 → 看门 → 跑 campaign/coffee）

用法：pythonw bg_launcher.py [card|coffee|fast3|fast|peak]
日志：app/bg.log
"""
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PY = Path(sys.executable)
PYC = PY.with_name("python.exe")
LOG = ROOT / "bg.log"


def log(msg):
    line = time.strftime("%H:%M:%S ") + "[launcher] " + str(msg)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def run(argv, timeout=None):
    try:
        p = subprocess.run(argv, cwd=str(ROOT), stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return p.returncode
    except subprocess.TimeoutExpired:
        return -9
    except OSError as e:
        log(f"启动失败 {argv[0]}: {e!r}")
        return -1


def kill_stale():
    """杀掉本会话里残留的旧运行器/对局进程（保留 clicker.py 和自己），免得两个脚本抢同一个界面"""
    ps = (
        "$sid=(Get-Process -Id $PID).SessionId; "
        "Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe' OR Name='python.exe'\" | "
        "Where-Object { $_.SessionId -eq $sid -and $_.ProcessId -ne " + str(os.getpid())
        + " -and $_.CommandLine -notmatch 'clicker\\.py' } | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
    )
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=90)
        return True
    except Exception as e:  # noqa: BLE001
        log(f"清理旧进程失败: {e!r}")
        return False


def game_window():
    try:
        sys.path.insert(0, str(ROOT))
        import capture
        capture.find_window()
        return True
    except BaseException:  # find_window 找不到时抛的是 SystemExit
        return False


def main():
    job = (sys.argv[1] if len(sys.argv) > 1 else "card").strip() or "card"
    log(f"启动链开始 job={job}")
    kill_stale()
    time.sleep(1.5)
    if not game_window():
        log("游戏没开 → 跑 launch_game.py")
        rc = run([str(PYC), str(HERE / "launch_game.py"), "--timeout", "240"], timeout=300)
        log(f"launch_game.py 退出 rc={rc}")
    else:
        log("游戏窗口已在")
    if job == "card":
        nav = [str(PYC), str(HERE / "goto_scarlet.py"), "--timeout", "600"]
        nav_name = "goto_scarlet.py"
    else:
        tab = "peak" if job == "peak" else "daily"
        nav = [str(PYC), str(HERE / "goto_coffee.py"), "--tab", tab, "--timeout", "600"]
        nav_name = f"goto_coffee.py --tab {tab}"
    log(f"跑 {nav_name}")
    rc = run(nav, timeout=660)
    log(f"{nav_name} 退出 rc={rc}")
    log(f"起 bg.py run {job}")
    subprocess.Popen([str(PY), str(ROOT / "bg.py"), "run", job], cwd=str(ROOT))
    log("启动链结束（bg.py 已在后台）")
    return 0


if __name__ == "__main__":
    sys.exit(main())