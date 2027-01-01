"""goto_scarlet.py — 从任意界面把游戏导航回「红藤秘弈」角色页（重启后无人值守用）

依据屏幕 OCR 文本判断当前停在哪一屏，按固定路线操作：
  标题页「CLICK TO START」→ 点击 → 等加载进入大世界
  大世界 → ESC 主菜单 → 城中动向 → 万能事务 → 红藤秘弈 → 快速移动 → 往前走一步 → F 交互
  红藤秘弈角色页（有「挑战」按钮）→ 完成，返回 0

用法：python goto_scarlet.py [--timeout 300]
退出码：0=已到角色页 / 1=超时没走到 / 2=环境问题（窗口/点击助手不可用）
日志：app/goto.log
"""
import argparse
import socket
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import nav_common  # noqa: E402
LOG = ROOT / "goto.log"


def log(msg):
    line = time.strftime("%H:%M:%S ") + str(msg)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass
    try:
        print(line, flush=True)
    except Exception:
        pass


def clicker_alive():
    """本会话的点击助手在线吗（端口按 Windows 会话分开，ping 回来的 sid 也要对得上）"""
    try:
        import json

        import capture

        with socket.create_connection(("127.0.0.1", capture.clicker_port()), timeout=0.5) as s:
            s.sendall(b'{"op":"ping"}')
            r = json.loads(s.recv(4096).decode())
        return r.get("sid") in (None, capture.session_id())
    except Exception:
        return False


def norm(lines):
    return [l["t"].replace(" ", "").replace("\u3000", "") for l in lines]


def find(lines, name):
    """找到文本完全等于 name 的那一行"""
    for l in lines:
        if l["t"].replace(" ", "") == name:
            return l
    return None


def find_contains(lines, sub):
    for l in lines:
        if sub in l["t"].replace(" ", ""):
            return l
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeout", type=int, default=600)
    o = ap.parse_args()
    import look
    import act
    import capture

    deadline = time.time() + o.timeout
    log(f"goto_scarlet 启动 timeout={o.timeout}")
    # 等游戏窗口 / 点击助手
    while time.time() < deadline:
        try:
            capture.find_window()
            break
        except SystemExit:
            time.sleep(2)
    else:
        log("等不到游戏窗口")
        return 2
    if not clicker_alive():
        # 点击助手没起来：和 bg.py 一样自己拉起来（提权会话里直接起 pythonw clicker.py）
        try:
            import bg
            log("点击助手不在线，启动它")
            bg.ensure_clicker()
        except Exception as e:  # noqa: BLE001
            log(f"启动点击助手失败: {e!r}")
    for _ in range(30):
        if clicker_alive():
            break
        time.sleep(1)
    else:
        log("点击助手不在线")
        return 2

    unknown = 0
    walked = 0
    at_table = False  # 已经点过「快速移动」传送到红藤秘弈所在的牌桌旁
    while time.time() < deadline:
        try:
            lines, _ = look.look()
        except Exception as e:  # noqa: BLE001
            log(f"截图/识别失败: {e!r}")
            time.sleep(2)
            continue
        texts = norm(lines)
        joined = "|".join(texts)

        # 1) 已经到红藤秘弈角色页（有「挑战」按钮）
        if "挑战" in texts and ("红藤秘弈" in joined or "秘密交易" in joined):
            log("已到红藤秘弈角色页（看到「挑战」）")
            return 0

        # 1b) 关卡选择页（有未完成的一局：有「继续游戏」）→ 交给 campaign 点继续游戏
        if "继续游戏" in texts:
            log("已在关卡选择页（有未完成的一局，campaign 会点「继续游戏」）")
            return 0

        # 1c) 已经在对局里（桌边服务 / 下一回合 / 知情者）→ campaign 的 pilot 会接着打
        if any(k in joined for k in ("桌边服务", "下一回合", "知情者")):
            log("已在对局内（交给 pilot 接着打）")
            return 0

        # 1d) 咖啡工坊里的暂停 / 结算 / 领奖界面 → 先一步步退出来（停在咖啡任务的界面时切回竞秘用）
        if nav_common.escape(lines, texts, joined, log, act):
            time.sleep(2.5)
            unknown = 0
            continue

        # 1e) 咖啡工坊页面（日常营业 / 峰值营业 两个页签）→ ESC 退回大世界
        if "日常营业" in joined and "峰值营业" in joined:
            log("咖啡工坊页面：按 ESC 退回大世界")
            act.act("key", "esc")
            time.sleep(2.5)
            unknown = 0
            continue

        # 1f) 结算提示页（「竞秘成功 / 胜利奖励 … 点击空白处继续」）→ 点一下继续
        if "点击空白处" in joined:
            l = find_contains(lines, "点击空白处") or lines[-1]
            log(f"提示页「点击空白处继续」：点击 ({l['cx']},{l['cy']})")
            act.act("click", l["cx"], l["cy"])
            time.sleep(2.5)
            unknown = 0
            continue

        # 2) 标题页 CLICK TO START / TAP TO START
        up = joined.upper()
        if "CLICK" in up or "TAP TO START" in up or "TAPTOSTART" in up:
            l = find_contains(lines, "CLICK") or find_contains(lines, "TAP")
            if l:
                log(f"标题页：点 CLICK TO START ({l['cx']},{l['cy']})")
                act.act("click", l["cx"], l["cy"])
                time.sleep(5)
                unknown = 0
                continue

        # 2b) 标题页还在片头/动画（只有 公告/设置/登出/修复，还没出现 CLICK TO START）→ 点屏幕中央（tap to start 任意处），
        #     有时要等快一点：点一下能催出 CLICK TO START，然后走 2)
        if "公告" in texts and "设置" in texts and ("登出" in texts or "修复" in texts):
            log("标题页（等 CLICK TO START 出现）：点屏幕中央 (960,540)")
            act.act("click", 960, 540)
            time.sleep(5)
            unknown = 0
            continue

        # 3) 地图上的红藤秘弈详情（有「快速移动」）
        if "快速移动" in texts:
            l = find(lines, "快速移动") or find_contains(lines, "快速移动")
            log(f"地图详情：点 快速移动 ({l['cx']},{l['cy']})")
            act.act("click", l["cx"], l["cy"])
            time.sleep(6)
            walked = 0
            at_table = True
            unknown = 0
            continue

        # 4) 万能事务列表（有 咖啡工坊 + 红藤秘弈）
        if "红藤秘弈" in texts and "咖啡工坊" in texts:
            l = find(lines, "红藤秘弈") or find_contains(lines, "红藤秘弈")
            log(f"万能事务：点 红藤秘弈 ({l['cx']},{l['cy']})")
            act.act("click", l["cx"], l["cy"])
            time.sleep(4)
            unknown = 0
            continue

        # 5) ESC 主菜单（有 城中动向，没有 万能事务 标题）
        if "城中动向" in texts and "万能事务" in texts:
            l = find(lines, "万能事务") or find_contains(lines, "万能事务")
            log(f"城中动向：点 万能事务 ({l['cx']},{l['cy']})")
            act.act("click", l["cx"], l["cy"])
            time.sleep(3)
            unknown = 0
            continue
        if "城中动向" in texts and ("万能事务" in joined or "商城" in texts or "线索板" in texts):
            l = find(lines, "城中动向") or find_contains(lines, "城中动向")
            log(f"主菜单：点 城中动向 ({l['cx']},{l['cy']})")
            act.act("click", l["cx"], l["cy"])
            time.sleep(3)
            unknown = 0
            continue

        # 6) 大世界里（右下角提示 功能轮盘 / 抓取 / 冲刺）
        if "功能轮盘" in joined or "抓取" in texts or "观察" in texts:
            if not at_table:
                # 还不在红藤秘弈牌桌旁：先开 ESC 主菜单走 城中动向 → 万能事务 → 红藤秘弈 → 快速移动
                log("大世界：按 ESC 打开主菜单")
                act.act("key", "esc")
                time.sleep(2.5)
                unknown = 0
                continue
            n = sum(1 for t in texts if "红藤秘弈" in t)
            if n >= 2:
                log("大世界：看到「红藤秘弈」交互提示，按 F")
                act.act("key", "f")
                time.sleep(3.5)
                unknown = 0
                continue
            if walked >= 8:
                log("大世界：走了 8 步还没看到交互提示，按 F 试试")
                act.act("key", "f")
                time.sleep(3.5)
                walked = 0
                unknown = 0
                continue
            # 朝前走一小步（按住 W）
            walked += 1
            log(f"大世界：往前走到牌桌（第 {walked} 步）")
            act.act("keydown", "w")
            time.sleep(1.0)
            act.act("keyup", "w")
            time.sleep(0.8)
            unknown = 0
            continue

        # 认不出的画面：可能还在加载，等一会儿；连续认不出再 ESC
        unknown += 1
        if unknown >= 8 and unknown % 4 == 0:
            log("画面认不出，按 ESC 回到可识别的界面")
            act.act("key", "esc")
        time.sleep(2.5)

    log("超时，没走到红藤秘弈角色页")
    return 1


if __name__ == "__main__":
    sys.exit(main())