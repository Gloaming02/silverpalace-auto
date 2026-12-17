"""Summary of research/results/order_v1017.csv (A = v1.0.17, B = same + knower re-order on leaving a shop).
Writes research/results/order_report.txt.

Time model (live 阿芙/红蔷薇 hands.jsonl, 2026-12-16, 81 hands): a play ~12 s, a discard ~6.5 s (medians), last action
of a round -> first action of the next ~34 s (median, incl. that last play), i.e. ~22 s for victory + income + shop;
reroll ~3 s, restart after a loss ~12 s. Drag time unknown: reported as a break-even value.
"""
import csv, json, math, os
from collections import Counter
HERE = os.path.dirname(os.path.abspath(__file__)); R = os.path.join(HERE, 'results')
T_PLAY, T_DISC, T_SHOP, T_REROLL, T_RESTART = 12.0, 6.5, 22.0, 3.0, 12.0
out = []


def say(*a):
    s = ' '.join(str(x) for x in a); print(s); out.append(s)


def sign_p(a, b):
    n = a + b
    if not n: return 1.0
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(a, b) + 1)) / 2 ** n)


def attempt_time(r, drag=0.0):
    lost = int(r['lost']); shops = (lost - 1) if lost else 13
    return (T_PLAY * int(r['plays']) + T_DISC * int(r['discards']) + T_SHOP * shops + T_REROLL * int(r['rerolls'])
            + T_RESTART + drag * int(r['drags']))


def first_divergence(a, b):
    """(round of B's first re-order, first differing play/discard/shop decision: round, A's, B's).
    Re-order entries exist only in B, so they are taken out before comparing decisions."""
    ta = json.loads(a['timeline'])
    tb_all = json.loads(b['timeline'])
    first_re = next((e[0] for e in tb_all if e[1] == 'reorder'), None)
    tb = [e for e in tb_all if e[1] != 'reorder']
    for x, y in zip(ta, tb):
        if x != y:
            return dict(首次换位回合=first_re, 首次决策分歧回合=x[0], A=x[1:], B=y[1:])
    return dict(首次换位回合=first_re, 首次决策分歧回合=None)


def main():
    rows = list(csv.DictReader(open(os.path.join(R, 'order_v1017.csv'), encoding='utf-8-sig')))
    say('# 知情者排序实验（v1.0.17 原版 A 与 只改排序 B），种子 70000–70599，structured 商店')
    for preset, label in (('afu', '阿芙 III'), ('rose', '红蔷薇 VIII')):
        d = {(r['arm'], int(r['seed'])): r for r in rows if r['preset'] == preset}
        seeds = sorted(s for (a, s) in d if a == 'A' and ('B', s) in d)
        n = len(seeds)
        A = [d['A', s] for s in seeds]; B = [d['B', s] for s in seeds]
        wa = sum(r['lost'] == '0' for r in A); wb = sum(r['lost'] == '0' for r in B)
        resc = [s for s in seeds if d['A', s]['lost'] != '0' and d['B', s]['lost'] == '0']
        regr = [s for s in seeds if d['A', s]['lost'] == '0' and d['B', s]['lost'] != '0']
        diff = (len(resc) - len(regr)) / n
        var = (len(resc) + len(regr) - (len(resc) - len(regr)) ** 2 / n) / n ** 2
        lo, hi = diff - 1.96 * math.sqrt(var), diff + 1.96 * math.sqrt(var)
        say(f'\n## {label}（{n} 对）')
        say(f'A 原版 {wa}/{n} = {wa / n:.1%}；B 排序 {wb}/{n} = {wb / n:.1%}；差值 {diff:+.1%}（配对 95% 区间 {lo:+.1%} 至 {hi:+.1%}）；'
            f'救回 {len(resc)}，回退 {len(regr)}，符号检验 p={sign_p(len(resc), len(regr)):.2g}')
        touched = [s for s in seeds if int(d['B', s]['reorders']) > 0]
        same = [s for s in seeds if d['A', s]['timeline'] == d['B', s]['timeline']]
        say(f'B 中实际发生换位的局 {len(touched)}/{n}；A、B 全部决策完全相同的局 {len(same)}/{n}'
            f'（未换位的局必然相同：{all(s in same for s in seeds if s not in touched)}）')
        ld = lambda X: Counter(('1–3' if 1 <= int(r['lost']) <= 3 else '4–6' if int(r['lost']) <= 6 else '7–13' if int(r['lost']) <= 13 else '14')
                               for r in X if r['lost'] != '0')
        say(f'输掉的回合分布 A {dict(sorted(ld(A).items()))}；B {dict(sorted(ld(B).items()))}')
        mean = lambda X, k: sum(int(r[k]) for r in X) / len(X)
        say('| 每局平均 | A | B | 只看换位局 A | 只看换位局 B |'); say('|---|---|---|---|---|')
        TA = [d['A', s] for s in touched]; TB = [d['B', s] for s in touched]
        for k, name in (('plays', '出牌'), ('discards', '弃牌'), ('rerolls', '刷新'), ('drags', '拖动（换位）'), ('reorders', '换位发生次数')):
            say(f'| {name} | {mean(A, k):.2f} | {mean(B, k):.2f} | {mean(TA, k) if TA else 0:.2f} | {mean(TB, k) if TB else 0:.2f} |')
        dr = Counter(int(r['drags']) for r in TB)
        say(f'换位局的拖动次数分布 {dict(sorted(dr.items()))}')
        # time per clear
        ta = sum(attempt_time(r) for r in A) / max(wa, 1)
        tb0 = sum(attempt_time(r) for r in B) / max(wb, 1)
        drags = sum(int(r['drags']) for r in B)
        say(f'平均每次通关耗时（含失败重开）：A {ta / 60:.2f} 分；B 不计拖动 {tb0 / 60:.2f} 分；B 每次通关平均拖动 {drags / max(wb, 1):.2f} 次')
        for dsec in (2, 5, 10, 20):
            tb = sum(attempt_time(r, dsec) for r in B) / max(wb, 1)
            say(f'  拖动 {dsec} 秒/次：B {tb / 60:.2f} 分（{(tb - ta) / 60:+.2f}）')
        if drags:
            be = (ta * wb - sum(attempt_time(r) for r in B)) / drags
            say(f'  盈亏平衡：每次拖动 ≤ {be:.0f} 秒时 B 的平均通关时间不长于 A' if be > 0 else
                f'  B 即使拖动不耗时也不比 A 快（差 {(tb0 - ta):.0f} 秒/次通关）')
        say(f'\n### 全部回退种子（A 赢、B 输）：{len(regr)} 局')
        for s in regr:
            a, b = d['A', s], d['B', s]
            fd = first_divergence(a, b)
            say(f'- {s}：B 输在第 {b["lost"]} 回合；B 换位 {b["reorders"]} 次 拖动 {b["drags"]}；首次分歧 {json.dumps(fd, ensure_ascii=False)}；'
                f'B 换位记录 {b["reorder_log"]}')
        say(f'\n### 全部救回种子（A 输、B 赢）：{len(resc)} 局')
        for s in resc:
            a, b = d['A', s], d['B', s]
            fd = first_divergence(a, b)
            say(f'- {s}：A 输在第 {a["lost"]} 回合；首次分歧 {json.dumps(fd, ensure_ascii=False)}；B 换位记录 {b["reorder_log"]}')
    open(os.path.join(R, 'order_report.txt'), 'w', encoding='utf8').write('\n'.join(out) + '\n')


if __name__ == '__main__':
    main()
