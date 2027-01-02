"""goto_coffee.py — 从任意界面把游戏导航到「咖啡工坊」的营业页面（日常营业 / 峰值营业页签）

依据屏幕 OCR 文本判断停在哪一屏，按固定路线操作：
  对局内 → ESC（暂停中）→ 暂时离开 → 确认（中途退出）→ 回到大世界
  大世界 → ESC 主菜单 → 城中动向 → 万能事务 → 咖啡工坊 → 快速移动 → 走到柜台 → F 交互
  咖啡工坊页面（日常营业 / 峰值营业 两个页签 + 开始制作）→ 按 --tab 点对应页签

用法：python goto_coffee.py [--tab daily|peak] [--timeout 300]
退出码：0=已到指定页签 / 1=超时没走到 / 2=环境问题（窗口/点击助手不可用）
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

# 日常营业页的关卡名（区分两个页签用；峰值营业页没有这些）
DAILY_WORDS = (
    "入门指南",
    "理论与实践",
    "奶与咖",
    "苦中亦有甜",
    "大胆的新尝试",
    "一点小小的挑战",
    "小杯",
)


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
    ap.add_argument("--tab", choices=["daily", "peak"], default="daily")
    ap.add_argument("--timeout", type=int, default=600)
    o = ap.parse_args()
    import look
    import act
    import capture

    deadline = time.time() + o.timeout
    log(f"goto_coffee 启动 tab={o.tab} timeout={o.timeout}")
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
    f_tries = 0
    at_shop = False  # 已经点过「快速移动」传送到咖啡工坊柜台旁
    while time.time() < deadline:
        try:
            lines, _ = look.look()
        except Exception as e:  # noqa: BLE001
            log(f"截图/识别失败: {e!r}")
            time.sleep(2)
            continue
        texts = norm(lines)
        joined = "|".join(texts)

        # 1) 咖啡工坊页面（有 日常营业 + 峰值营业 页签，且有 开始制作 或关卡名）
        if "日常营业" in joined and "峰值营业" in joined and (
            "开始制作" in joined or any(w in joined for w in DAILY_WORDS)
        ):
            on_daily = any(w in joined for w in DAILY_WORDS)
            want_daily = o.tab == "daily"
            if on_daily == want_daily:
                log(f"已到咖啡工坊页面（{'日常营业' if on_daily else '峰值营业'} 页签）")
                return 0
            tab_name = "日常营业" if want_daily else "峰值营业"
            l = find(lines, tab_name) or find_contains(lines, tab_name)
            if l:
                log(f"咖啡工坊页面：点页签 {tab_name} ({l['cx']},{l['cy']})")
                act.act("click", l["cx"], l["cy"])
                time.sleep(2.5)
                unknown = 0
                continue

        # 1a) 竞秘结算提示页（「竞秘成功 / 胜利奖励 … 点击空白处继续」）→ 点一下继续往下走
        if "点击空白处" in joined:
            l = find_contains(lines, "点击空白处") or lines[-1]
            log(f"提示页「点击空白处继续」：点击 ({l['cx']},{l['cy']})")
            act.act("click", l["cx"], l["cy"])
            time.sleep(2.5)
            unknown = 0
            continue

        # 1b) 咖啡营业中 / 结算 / 领奖界面（上次任务停在这里）→ 先退回到咖啡工坊页面
        if nav_common.escape(lines, texts, joined, log, act):
            time.sleep(2.5)
            unknown = 0
            continue

        # 2) 对局暂停菜单（暂停中 / 继续 / 暂时离开 / 终止并结算）
        if "暂时离开" in texts:
            l = find(lines, "暂时离开") or find_contains(lines, "暂时离开")
            log(f"对局暂停中：点 暂时离开 ({l['cx']},{l['cy']})")
            act.act("click", l["cx"], l["cy"])
            time.sleep(2.5)
            unknown = 0
            continue

        # 2b) 竞秘对局内（还没按 ESC）→ 按 ESC 调出「暂停中」菜单
        if any(k in joined for k in ("桌边服务", "下一回合", "知情者")):
            log("竞秘对局内：按 ESC 打开暂停菜单")
            act.act("key", "esc")
            time.sleep(2.5)
            unknown = 0
            continue

        # 3) 「中途退出」确认框 → 确认（保留当前进度）
        if "确认" in texts and "取消" in texts and ("中途退出" in joined or "保留当前进度" in joined):
            l = find(lines, "确认") or find_contains(lines, "确认")
            log(f"中途退出确认：点 确认 ({l['cx']},{l['cy']})")
            act.act("click", l["cx"], l["cy"])
            time.sleep(4.5)
            unknown = 0
            continue

        # 4) 万能事务列表（有 咖啡工坊 + 同排的其它项目）
        if "咖啡工坊" in texts and any(
            k in texts for k in ("红藤秘弈", "侦破高危人员", "皇家骑术竞技赛")
        ):
            l = find(lines, "咖啡工坊") or find_contains(lines, "咖啡工坊")
            log(f"万能事务：点 咖啡工坊 ({l['cx']},{l['cy']})")
            act.act("click", l["cx"], l["cy"])
            time.sleep(3.5)
            unknown = 0
            continue

        # 5) 地图详情（有 快速移动）
        if "快速移动" in texts:
            l = find(lines, "快速移动") or find_contains(lines, "快速移动")
            log(f"地图详情：点 快速移动 ({l['cx']},{l['cy']})")
            act.act("click", l["cx"], l["cy"])
            time.sleep(7)
            walked = 0
            f_tries = 0
            at_shop = True
            unknown = 0
            continue

        # 6) 城中动向（万能事务入口）/ ESC 主菜单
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

        # 7) 大世界里（右下角提示 功能轮盘 / 抓取 / 观察）
        if "功能轮盘" in joined or "抓取" in texts or "观察" in texts:
            if not at_shop:
                # 还不在咖啡工坊柜台旁：开 ESC 主菜单走 城中动向 → 万能事务 → 咖啡工坊 → 快速移动
                log("大世界：按 ESC 打开主菜单")
                act.act("key", "esc")
                time.sleep(2.5)
                unknown = 0
                continue
            prompt = any("咖啡工坊" in l["t"] and l["cy"] >= 520 for l in lines)
            if prompt and f_tries < 3:
                f_tries += 1
                log(f"大世界：看到「咖啡工坊」交互提示，按 F（第 {f_tries} 次）")
                act.act("key", "f")
                time.sleep(4)
                unknown = 0
                continue
            if f_tries >= 3:
                f_tries = 0
                walked = 0
            if walked >= 8:
                log("大世界：走了 8 步还没到柜台，按 F 试试")
                act.act("key", "f")
                time.sleep(4)
                walked = 0
                unknown = 0
                continue
            walked += 1
            log(f"大世界：往咖啡工坊柜台走（第 {walked} 步）")
            act.act("keydown", "w")
            time.sleep(0.9)
            act.act("keyup", "w")
            time.sleep(0.8)
            unknown = 0
            continue

        # 8) 标题页 CLICK TO START / TAP TO START
        up = joined.upper()
        if "CLICK" in up or "TAP TO START" in up or "TAPTOSTART" in up:
            l = find_contains(lines, "CLICK") or find_contains(lines, "TAP")
            if l:
                log(f"标题页：点 CLICK TO START ({l['cx']},{l['cy']})")
                act.act("click", l["cx"], l["cy"])
                time.sleep(5)
                unknown = 0
                continue

        # 8b) 标题页还在片头/动画（只有 公告/设置/登出/修复，还没出现 CLICK TO START）→ 点屏幕中央（tap to start 任意处）
        if "公告" in texts and "设置" in texts and ("登出" in texts or "修复" in texts):
            log("标题页（等 CLICK TO START 出现）：点屏幕中央 (960,540)")
            act.act("click", 960, 540)
            time.sleep(5)
            unknown = 0
            continue

        # 认不出的画面：可能在对局/角色页/关卡选择/结算/商店/加载中，等一会儿再 ESC
        unknown += 1
        if unknown >= 8 and unknown % 4 == 0:
            log("画面认不出，按 ESC 回到可识别的界面")
            act.act("key", "esc")
            at_shop = False
        time.sleep(2.5)

    log("超时，没走到咖啡工坊页面")
    return 1


if __name__ == "__main__":
    sys.exit(main())