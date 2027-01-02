"""bg.py — SilverPalace 自动助手 · 无界面后台运行器

给「后台运行」和「子会话运行」用：不开窗口，只做四件事——
  1. 确保点击助手 clicker.py 在线（没在线就拉起来）
  2. 等游戏窗口就绪（1920×1080、没有最小化）
  3. 按任务运行 campaign.py（竞秘）或 coffee/coffee.py（咖啡工坊）
  4. 看门：轮询 bg.stop（也认 F8 / card.stop / coffee/stop.flag），需要时优雅停止

用法：
  python bg.py run card                 竞秘：自动推关（默认自动领奖、旧策略）
  python bg.py run coffee               咖啡工坊：日常营业
  python bg.py run peak                 咖啡工坊：峰值营业
  python bg.py run fast                 咖啡工坊：日常·速刷
  python bg.py status                   看当前状态
  python bg.py stop                     停止（写 bg.stop，运行器会通知子进程退出）

选项（仅 run）：
  --no-rewards            竞秘不勾「自动领奖」（默认 --rewards 开启）
  --enhanced / --classic  竞秘新策略(测试) / 旧策略（默认 --classic）
  --skip-selection-check  关掉选牌后校验（默认开）
  --one-character         当前角色全通后停
  --kurati-flush          库拉蒂主动弃牌
  --wait-game N           等游戏的秒数（默认 300，0=立刻检查）
  --restart N             子进程意外退出后等 N 秒自动重来（默认 0 不重来）
日志写 bg.log；状态写 bg_state.json。"""

import argparse
import ctypes
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = Path(sys.executable)
BG_LOG = ROOT / "bg.log"
STATE = ROOT / "bg_state.json"
STOP = ROOT / "bg.stop"
COFFEE_DIR = ROOT / "coffee"


def log(msg):
    line = time.strftime("%H:%M:%S ") + str(msg)
    try:
        with open(BG_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass
    if sys.stdout:
        try:
            print(line, flush=True)
        except Exception:
            pass


def write_state(**kw):
    data = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "pid": os.getpid(), **kw}
    try:
        STATE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def clear_state():
    try:
        STATE.unlink(missing_ok=True)
    except OSError:
        pass


def pid_alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x100000, False, pid)  # SYNCHRONIZE
    if not h:
        return k.GetLastError() == 5
    try:
        return k.WaitForSingleObject(h, 0) == 258  # WAIT_TIMEOUT -> still running
    finally:
        k.CloseHandle(h)


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def clicker_up():
    """本会话的点击助手在线吗：有 JSON 应答、且回答的是同一个 Windows 会话（端口按会话分开，sid 再核一次）。
    注意：没有游戏窗口时它的 ping 也回 ok:false。"""
    try:
        import capture

        sid = capture.session_id()
        with socket.create_connection(("127.0.0.1", capture.clicker_port()), timeout=0.25) as s:
            s.sendall(b'{"op":"ping"}')
            r = json.loads(s.recv(4096))
            return r.get("sid") in (None, sid)
    except Exception:
        return False


def ensure_clicker():
    if clicker_up():
        return True
    log("点击助手不在线，启动 clicker.py")
    clicker = ROOT / "clicker.py"
    if is_admin():
        subprocess.Popen(
            [str(PY), "-I", str(clicker)],
            cwd=str(ROOT),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    else:
        r = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", str(PY.with_name("pythonw.exe")), f'-I "{clicker}"', str(ROOT), 0
        )
        if r <= 32:
            log("请求管理员权限失败（点击助手需要管理员）")
            return False
    for _ in range(40):
        time.sleep(0.5)
        if clicker_up():
            log("点击助手已上线")
            return True
    log("点击助手 20 秒没响应")
    return False


def game_ready():
    """(ok, 描述) —— 与 app.pyw 一样的判定：窗口存在、没最小化、客户区为 16:9（至少 1280×720）"""
    try:
        import capture
    except Exception as e:  # noqa: BLE001
        return False, f"依赖缺失: {e!r}"
    try:
        h = capture.find_window()
        if capture.u.IsIconic(h):
            return False, "游戏窗口被最小化"
        b = capture.client_rect(h)
        w, hh = b["width"], b["height"]
        return capture.supported(w, hh), f"{w}×{hh}"
    except SystemExit:
        return False, "未检测到游戏窗口"
    except Exception as e:  # noqa: BLE001
        return False, repr(e)


def wait_game(seconds):
    deadline = time.monotonic() + max(0, seconds)
    last = None
    while True:
        ok, desc = game_ready()
        if ok:
            if last != "ok":
                log("游戏窗口就绪（16:9）")
            return True
        if desc != last:
            log(f"等待游戏窗口：{desc}")
            last = desc
        if time.monotonic() >= deadline:
            return False
        time.sleep(2)


def child_spec(job, o):
    """返回 (命令行, 工作目录, 停止标志路径)"""
    if job == "card":
        args = ["--rewards"] if o.rewards else []
        args.append("--enhanced" if o.enhanced else "--classic")
        if o.skip_selection_check:
            args.append("--skip-selection-check")
        if o.one_character:
            args.append("--one-character")
        if o.kurati_flush:
            args.append("--kurati-flush")
        return [str(PY), "-I", "-X", "utf8", str(ROOT / "campaign.py")] + args, ROOT, ROOT / "card.stop"
    suffix = {"coffee": [], "peak": ["peak"], "fast": ["fast"], "fast3": ["fast3"]}[job]
    return [str(PY), "-X", "utf8", str(COFFEE_DIR / "coffee.py")] + suffix, COFFEE_DIR, COFFEE_DIR / "stop.flag"


def stop_graceful(child, stop_flag, wait_s=45):
    """先按原有优雅方式（停止标志文件）通知子进程，超时再强杀"""
    try:
        stop_flag.touch()
    except OSError:
        pass
    deadline = time.monotonic() + wait_s
    while child.poll() is None and time.monotonic() < deadline:
        time.sleep(0.5)
    if child.poll() is None:
        log(f"子进程 {wait_s} 秒没停，强制结束")
        try:
            child.kill()
        except OSError:
            pass
        return "killed"
    return "stopped"


def cmd_run(job, o):
    kernel = ctypes.windll.kernel32
    kernel.CreateMutexW.restype = ctypes.c_void_p
    mutex = kernel.CreateMutexW(None, False, r"Local\SilverPalaceBg")  # Local：每个 Windows 会话各一个运行器
    if not mutex or kernel.GetLastError() == 183:
        log("已有后台运行器在跑，退出")
        return 2
    try:
        # 清掉上一次 03_stop 留下的停止标志，否则子进程一启动就会自停
        for p in (STOP, ROOT / "card.stop", COFFEE_DIR / "stop.flag"):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass
        write_state(job=job, phase="starting")
        log(f"后台运行器启动 job={job} pid={os.getpid()} session={os.getpid() and _sid()} admin={is_admin()}")
        log(
            f"选项 rewards={o.rewards} enhanced={o.enhanced} "
            f"skip_selection_check={o.skip_selection_check} one_character={o.one_character} kurati_flush={o.kurati_flush}"
        )
        if not ensure_clicker():
            write_state(job=job, phase="error", msg="点击助手不在线")
            return 3
        if not wait_game(o.wait_game):
            log("等不到游戏窗口，退出")
            write_state(job=job, phase="error", msg="游戏窗口未就绪")
            return 4

        restarts = 0
        while True:
            if STOP.exists():
                log("收到停止请求")
                break
            argv, cwd, stop_flag = child_spec(job, o)
            try:
                stop_flag.unlink(missing_ok=True)
            except OSError:
                pass
            out_path = ROOT / ("pilot_run.txt" if job == "card" else "coffee/coffee_run.txt")
            out_path.parent.mkdir(exist_ok=True)
            env = {**os.environ, "PYTHONIOENCODING": "utf-8:replace", "PYTHONUTF8": "1"}
            with open(out_path, "a", encoding="utf-8", errors="replace") as out:
                child = subprocess.Popen(
                    argv,
                    cwd=str(cwd),
                    stdin=subprocess.DEVNULL,
                    stdout=out,
                    stderr=subprocess.STDOUT,
                    env=env,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            script = next((Path(a).name for a in argv if a.endswith(".py")), argv[0])
            log(f"已启动 {script} pid={child.pid} job={job}")
            write_state(job=job, phase="running", child=child.pid, restarts=restarts)
            stop_reason = None
            while child.poll() is None:
                if STOP.exists():
                    log("收到停止请求，通知子进程退出")
                    stop_reason = stop_graceful(child, stop_flag)
                    break
                time.sleep(0.5)
            rc = child.poll()
            if stop_reason is None:
                log(f"任务自行结束 rc={rc}")
            else:
                log(f"任务已停止（{stop_reason}） rc={rc}")
            if STOP.exists() or stop_reason or o.restart <= 0 or restarts >= o.max_restarts:
                break
            restarts += 1
            log(f"{o.restart} 秒后自动重来（第 {restarts} 次）")
            t = time.monotonic() + o.restart
            while time.monotonic() < t and not STOP.exists():
                time.sleep(0.5)

        log("后台运行器退出")
        for p in (STOP, ROOT / "card.stop", COFFEE_DIR / "stop.flag"):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass
        return 0
    finally:
        clear_state()
        try:
            kernel.CloseHandle(ctypes.c_void_p(mutex))
        except Exception:
            pass


def _sid():
    try:
        sid = ctypes.c_ulong(0)
        ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(sid))
        return sid.value
    except Exception:
        return -1


def cmd_status():
    info = {"clicker": clicker_up(), "admin": is_admin(), "session": _sid()}
    ok, desc = game_ready()
    info["game"] = desc
    try:
        st = json.loads(STATE.read_text(encoding="utf-8"))
        info["state"] = st
        info["bg_alive"] = pid_alive(st.get("pid"))
        if st.get("child"):
            info["child_alive"] = pid_alive(st.get("child"))
    except (OSError, ValueError):
        info["state"] = None
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_stop():
    STOP.write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
    for p in (ROOT / "card.stop", COFFEE_DIR / "stop.flag"):
        try:
            p.touch()
        except OSError:
            pass
    print("已发送停止请求（bg.stop）")
    return 0


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="SilverPalace 自动助手 · 无界面后台运行器")
    sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("run")
    r.add_argument("job", choices=["card", "coffee", "fast3", "fast", "peak"])
    r.add_argument("--rewards", dest="rewards", action="store_true", default=True)
    r.add_argument("--no-rewards", dest="rewards", action="store_false")
    r.add_argument("--enhanced", action="store_true", default=False)
    r.add_argument("--classic", dest="enhanced", action="store_false")
    r.add_argument("--skip-selection-check", action="store_true", default=False)
    r.add_argument("--one-character", action="store_true", default=False)
    r.add_argument("--kurati-flush", action="store_true", default=False)
    r.add_argument("--wait-game", type=int, default=300)
    r.add_argument("--restart", type=int, default=0)
    r.add_argument("--max-restarts", type=int, default=20)
    sub.add_parser("status")
    sub.add_parser("stop")
    o = ap.parse_args(argv)
    if o.cmd == "run":
        return cmd_run(o.job, o)
    if o.cmd == "status":
        return cmd_status()
    if o.cmd == "stop":
        return cmd_stop()
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())