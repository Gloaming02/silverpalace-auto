"""Summaries for the growth-knower study (offline). Reads whatever of these exists:
  results/growth_e1_part1_valid.csv, growth_e1_A.csv, growth_e1_C.csv   injected cards (mechanism), seeds 50000-50599
  results/growth_e2.csv, growth_e2_C.csv, growth_e2_D.csv              natural shops / active search, seeds 51000-53999
growth_e1_oldprice_INVALID.csv (饱和集 / 苦修 injected at the wrong price) is never read.
Writes results/growth_report.txt.
Time model (6 live 阿芙 III runs, 2026-12-16): one round incl. its shop ~50 s (39-67 s), restart ~12 s, reroll ~3 s.
"""
import csv, json, math, os, sys
from collections import Counter, defaultdict
HERE = os.path.dirname(os.path.abspath(__file__))
R = os.path.join(HERE, 'results')
BASE = 'value_h6r25+thrift_cap'
T_ROUND, T_RESTART, T_REROLL = 50.0, 12.0, 3.0
out = []


def say(*a):
    s = ' '.join(str(x) for x in a); print(s); out.append(s)


def wilson(k, n, z=1.96):
    if not n: return (0, 0)
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n); h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)


def sign_p(a, b):
    n = a + b
    if not n: return 1.0
    k = min(a, b)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def load(*names):
    rows = []
    for n in names:
        f = os.path.join(R, n)
        if os.path.exists(f):
            rows += list(csv.DictReader(open(f, encoding='utf-8-sig')))
    return rows


def arm_label(p):
    return p.replace(BASE, '基准') or '基准'


def compare(rows, preset, title):
    d = {(r['policy'], int(r['seed'])): r for r in rows if r['preset'] == preset}
    base = {s: r for (p, s), r in d.items() if p == BASE or p == BASE + '#log=1'}
    arms = sorted({p for p, s in d}, key=lambda p: (p not in (BASE, BASE + '#log=1'), p))
    say(f'\n### {title}（{preset}）')
    say('| 方案 | 局数 | 胜率 | 95% 区间 | 负转胜 | 胜转负 | 符号检验 p | 输在1–6 | 输在7–13 | 输在第14 | 第7回合钱 |')
    say('|---|---|---|---|---|---|---|---|---|---|---|')
    for p in arms:
        rs = [r for (q, s), r in d.items() if q == p]
        n = len(rs); w = sum(r['lost'] == '0' for r in rs); lo, hi = wilson(w, n)
        resc = sum(1 for r in rs if int(r['seed']) in base and base[int(r['seed'])]['lost'] != '0' and r['lost'] == '0')
        reg = sum(1 for r in rs if int(r['seed']) in base and base[int(r['seed'])]['lost'] == '0' and r['lost'] != '0')
        L = Counter(int(r['lost']) for r in rs)
        m7 = [int(r['money'].split()[6]) for r in rs if len(r['money'].split()) > 6]
        say(f'| {arm_label(p)} | {n} | {w / n:.1%} | {lo:.1%}–{hi:.1%} | {resc} | {reg} | {sign_p(resc, reg):.2g} | '
            f'{sum(v for k, v in L.items() if 1 <= k <= 6)} | {sum(v for k, v in L.items() if 7 <= k <= 13)} | {L[14]} | '
            f'{sum(m7) / len(m7):.1f} |' if m7 else '')


def holding(rows, preset, arm):
    """Core cards held at the start of rounds 2-5 (grow_first = first round held at round start)."""
    rs = [r for r in rows if r['preset'] == preset and r['policy'] == arm]
    if not rs: return
    say(f'\n#### {arm_label(arm)}：开局后持有核心卡的情况（{preset}，{len(rs)} 局）')
    say('| 第几回合开始时 | 无核心 | 只有双射之冠 | 只有饱和集 | 两张都有 | 无核心时胜率 | 单核心时胜率 | 双核心时胜率 |')
    say('|---|---|---|---|---|---|---|---|')
    for k in (2, 3, 4, 5):
        alive = [r for r in rs if r['lost'] == '0' or int(r['lost']) >= k]   # reached round k
        g = defaultdict(list)
        for r in alive:
            f = json.loads(r['grow_first'] or '{}')
            has = {n for n in ('双射之冠', '饱和集') if f.get(n, 99) <= k}
            g['none' if not has else 'both' if len(has) == 2 else ('ss' if '双射之冠' in has else 'bh')].append(r['lost'] == '0')
        n = len(rs)
        cell = lambda key: f'{len(g[key]) / n:.1%}'
        win = lambda keys: (lambda v: f'{sum(v) / len(v):.1%}（{len(v)}）' if v else '—')([x for kk in keys for x in g[kk]])
        say(f'| {k} | {cell("none")} | {cell("ss")} | {cell("bh")} | {cell("both")} | {win(["none"])} | '
            f'{win(["ss", "bh"])} | {win(["both"])} |')
    lost_before = sum(1 for r in rs if r['lost'] != '0' and int(r['lost']) < 5)
    say(f'（占比的分母是全部开局；第 5 回合前已经输掉的 {lost_before} 局不计入各列）')


def funnel(rows, preset, arm):
    """Appeared / affordable / acquired by round, natural shops (core_seen logs every core card on a screen)."""
    rs = [r for r in rows if r['preset'] == preset and r['policy'] == arm]
    if not rs or 'core_seen' not in rs[0]: return
    say(f'\n#### {arm_label(arm)}：前三回合（商店在第1–3回合后）出现 / 买得起 / 实际获得（{preset}）')
    for name in ('双射之冠', '饱和集', 'either'):
        appear = afford = got = 0
        for r in rs:
            seen = [x for x in json.loads(r['core_seen'] or '[]') if x[0] <= 3 and (name == 'either' or x[2] == name)]
            f = json.loads(r['grow_first'] or '{}')
            if seen: appear += 1
            if any(m >= p for _, m, _, p in seen): afford += 1
            if any(f.get(n, 99) <= 4 for n in (('双射之冠', '饱和集') if name == 'either' else (name,))): got += 1
        n = len(rs)
        say(f'{name if name != "either" else "任一张"}：出现 {appear / n:.1%}，出现且当时买得起 {afford / n:.1%}，'
            f'第4回合开始前已持有 {got / n:.1%}；出现但买不起 {(appear - afford) / n:.1%}')
    rr = [sum(1 for e in json.loads(r['events'] or '[]') if e[1] == 'reroll' and e[0] <= 3) for r in rs]
    say(f'前三回合平均刷新次数 {sum(rr) / len(rr):.2f}')


def restart_time(rows, preset, arm):
    """Mean wall time per clear if the run is restarted when no core card is held at the start of round K."""
    rs = [r for r in rows if r['preset'] == preset and r['policy'] == arm]
    if not rs: return
    say(f'\n#### {arm_label(arm)}：重开规则与平均通关时间（{preset}，每回合 {T_ROUND:.0f} 秒，重开 {T_RESTART:.0f} 秒）')
    say('| 规则 | 每次开局保留比例 | 每次开局的通关率 | 平均每次开局耗时 | 平均每次通关耗时 | 平均需要开局次数 |')
    say('|---|---|---|---|---|---|')
    def rounds_played(r):
        return 14 if r['lost'] == '0' else int(r['lost'])
    def rerolls(r, upto=99):
        return sum(1 for e in json.loads(r['events'] or '[]') if e[1] == 'reroll' and e[0] <= upto)
    rules = [('不重开', None)] + [(f'第{k}回合开始时无核心卡就重开', k) for k in (2, 3, 4, 5)]
    for label, k in rules:
        tot_t = wins = kept = 0
        for r in rs:
            f = json.loads(r['grow_first'] or '{}')
            has = any(f.get(n, 99) <= k for n in ('双射之冠', '饱和集')) if k else True
            died_before = r['lost'] != '0' and k and int(r['lost']) < k
            if k and not has and not died_before:
                tot_t += (k - 1) * T_ROUND + rerolls(r, k - 1) * T_REROLL + T_RESTART
                continue
            kept += 1
            tot_t += rounds_played(r) * T_ROUND + rerolls(r) * T_REROLL + T_RESTART
            wins += r['lost'] == '0'
        n = len(rs)
        if not wins: say(f'| {label} | {kept / n:.1%} | 0 | — | — | — |'); continue
        say(f'| {label} | {kept / n:.1%} | {wins / n:.1%} | {tot_t / n / 60:.1f} 分 | {tot_t / wins / 60:.1f} 分 | {n / wins:.2f} |')


def by_shop(rows, title, shops):
    """Sensitivity tables: same seeds across shop/rule variants; each arm vs livefull and vs the 基准 arm on the same variant."""
    say(f'\n## {title}')
    for preset in ('afu', 'rose'):
        say(f'\n### {preset}')
        say('| 商店/规则假设 | 方案 | 局数 | 胜率 | 95% 区间 | 对比 livefull 负转胜/胜转负 | 对比基准 负转胜/胜转负 | 输在1–6 | 输在7–13 | 输在第14 |')
        say('|---|---|---|---|---|---|---|---|---|---|')
        for shop in shops:
            d = defaultdict(dict)
            for r in rows:
                if r['preset'] == preset and r['shop'] == shop:
                    d[r['policy']][int(r['seed'])] = r
            if not d: continue
            lf = d.get('livefull', {}); bs = d.get(BASE + '#log=1') or d.get(BASE) or {}
            for pol in sorted(d, key=lambda q: (q != 'livefull', q not in (BASE, BASE + '#log=1'), q)):
                rs = d[pol]; n = len(rs); w = sum(r['lost'] == '0' for r in rs.values()); lo, hi = wilson(w, n)
                def pair(ref):
                    if not ref or ref is rs: return '—'
                    a = sum(1 for s, r in rs.items() if s in ref and ref[s]['lost'] != '0' and r['lost'] == '0')
                    b = sum(1 for s, r in rs.items() if s in ref and ref[s]['lost'] == '0' and r['lost'] != '0')
                    return f'{a}/{b} (p={sign_p(a, b):.2g})'
                L = Counter(int(r['lost']) for r in rs.values())
                say(f'| {shop} | {arm_label(pol)} | {n} | {w / n:.1%} | {lo:.1%}–{hi:.1%} | {pair(lf)} | {pair(bs)} | '
                    f'{sum(v for k, v in L.items() if 1 <= k <= 6)} | {sum(v for k, v in L.items() if 7 <= k <= 13)} | {L[14]} |')


def main():
    say('# 成长卡研究结果（模拟器，离线）')
    e1 = load('growth_e1_part1_valid.csv', 'growth_e1_A.csv', 'growth_e1_C.csv')
    if e1:
        say('\n## 一、注入实验（机制实验：人为把卡放进第一屏左上角并强制买下；与自然出现严格分开）')
        say('种子 50000–50599，每组与"基准"同种子配对。注入回合 r = 第 r 回合结束后的商店，从第 r+1 回合起持有。')
        for p in ('afu', 'rose'):
            compare(e1, p, '注入实验')
    e2 = load('growth_e2.csv', 'growth_e2_C.csv', 'growth_e2_D.csv')
    if e2:
        say('\n## 二、自然商店：禁买 / 优先买 / 主动搜索（种子 51000–53999）')
        for p in ('afu', 'rose'):
            compare(e2, p, '自然商店')
            for arm in sorted({r['policy'] for r in e2 if r['preset'] == p}):
                holding(e2, p, arm)
                funnel(e2, p, arm)
                restart_time(e2, p, arm)
    sens = load('growth_sens.csv')
    if sens:
        by_shop(sens, '三、商店假设敏感性（种子 54000–54599；s_core70/130 = 核心卡出现率 ×0.7/×1.3，s_edp15/32 = 属性总率 15%/32%）',
                ['structured', 's_core70', 's_core130', 's_edp15', 's_edp32'])
    rules = load('growth_rules.csv', 'growth_rules_nosell.csv', 'growth_rules_inj_sat.csv', 'growth_rules_inj_ss.csv', 'growth_rules_inj_ss_part2.csv')
    if rules:
        by_shop(rules, '四、卡牌规则误读敏感性（种子 55000–55599；只改"真实游戏"，机器人仍按原规则推算）。'
                'r_sat2=饱和集每次+2，r_sat0=饱和集不成长，r_ss2=双射之冠只认对子和两对，r_nobonus=三张未实测加成都不存在',
                ['structured', 'r_sat2', 'r_sat0', 'r_ss2', 'r_nobonus'])
    open(os.path.join(R, 'growth_report.txt'), 'w', encoding='utf8').write('\n'.join(out) + '\n')


if __name__ == '__main__':
    main()
