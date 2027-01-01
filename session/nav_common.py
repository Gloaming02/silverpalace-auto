"""nav_common.py — goto_scarlet.py / goto_coffee.py 共用：从「咖啡工坊」里的营业/暂停/结算/领奖界面退出来

按 OCR 文本识别下面几种界面并点对应的退出按钮；返回 True 表示点了一下，调用方应重新截图：

  咖啡营业中按 ESC 的浮层（继续制作 / 退出经营）        → 点 退出经营
  「结束经营」确认框（结束经营 + 确认 + 取消）            → 点 确认
  营业结算页（营业完成 / 营业失败 + 退出 + 重新挑战）     → 点 退出
  领奖页（领取奖励 + 跳过并退出）                        → 点 跳过并退出
  咖啡工坊页面按 ESC 的确认框（是否退出咖啡工坊？返回/退出）→ 点 退出

退出后一般回到 咖啡工坊 的 日常营业 / 峰值营业 页签（再由调用方 ESC 回大世界）。
"""


def _find(lines, name):
    for l in lines:
        if l["t"].replace(" ", "") == name:
            return l
    return None


def _find_contains(lines, sub):
    for l in lines:
        if sub in l["t"].replace(" ", ""):
            return l
    return None


def escape(lines, texts, joined, log, act):
    # 1) 咖啡营业中的暂停浮层
    if "退出经营" in texts and ("继续制作" in texts or "暂停中" in texts):
        l = _find(lines, "退出经营") or _find_contains(lines, "退出经营")
        log(f"咖啡暂停：点 退出经营 ({l['cx']},{l['cy']})")
        act.act("click", l["cx"], l["cy"])
        return True
    # 2) 「结束经营」确认框
    if ("结束经营" in joined or "结束当前" in joined) and "确认" in texts and "取消" in texts:
        l = _find(lines, "确认") or _find_contains(lines, "确认")
        log(f"结束经营确认：点 确认 ({l['cx']},{l['cy']})")
        act.act("click", l["cx"], l["cy"])
        return True
    # 3) 营业结算页（营业完成 / 营业失败：有 退出 + 重新挑战）
    if "退出" in texts and "重新挑战" in texts and (
        "营业完成" in joined or "营业失败" in joined or "经营评分" in joined
    ):
        l = _find(lines, "退出")
        log(f"营业结算：点 退出 ({l['cx']},{l['cy']})")
        act.act("click", l["cx"], l["cy"])
        return True
    # 4) 领奖页：跳过并退出
    if "跳过并退出" in texts and "领取奖励" in texts:
        l = _find(lines, "跳过并退出") or _find_contains(lines, "跳过并退出")
        log(f"领奖页：点 跳过并退出 ({l['cx']},{l['cy']})")
        act.act("click", l["cx"], l["cy"])
        return True
    # 5) 咖啡工坊页面按 ESC 后的确认框：是否退出咖啡工坊？ 返回 / 退出
    if "退出咖啡" in joined and "退出" in texts and ("返回" in texts or "取消" in texts):
        l = _find(lines, "退出")
        if l:
            log(f"退出咖啡工坊确认：点 退出 ({l['cx']},{l['cy']})")
            act.act("click", l["cx"], l["cy"])
            return True
    return False