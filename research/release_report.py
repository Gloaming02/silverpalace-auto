"""Report for release_eval.py CSVs.  python research/release_report.py results/release_valid.csv [--out results/x.txt]

Time model (81 live hands, 2026-12-16): play 12 s, discard 6.5 s, round transition (victory + income + shop) 22 s,
reroll 3 s, swap (sell + buy) 5 s, restart after a loss 12 s. Compute time of the bot is added from the recorded
decision / shop timings (measured in parallel worker processes, i.e. pessimistic).
"""
import csv, json, math, sys
from collections import Counter, defaultdict
T_PLAY, T_DISC, T_SHOP, T_REROLL, T_SWAP, T_RESTART = 12.0, 6.5, 22.0, 3.0, 5.0, 12.0
out = []


def say(*a):
    s = ' '.join(str(x) for x in a); print(s); out.append(s)


def wilson(k, n, z=1.96):
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n); h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c - h) / d, (c + h) / d


def sign_p(a, b):
    n = a + b
    if not n: return 1.0
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(a, b) + 1)) / 2 ** n)


def paired(X, Y, seeds):
    """Y vs X: rescued, regressed, diff, 95% CI (paired normal approximation)."""
    n = len(seeds)
    r = [s for s in seeds if X[s]['lost'] != '0' and Y[s]['lost'] == '0']
    g = [s for s in seeds if X[s]['lost'] == '0' and Y[s]['lost'] != '0']
    d = (len(r) - len(g)) / n
    var = (len(r) + len(g) - (len(r) - len(g)) ** 2 / n) / n ** 2
    return r, g, d, d - 1.96 * math.sqrt(var), d + 1.96 * math.sqrt(var)


def attempt_secs(r, compute=True):
    lost = int(r['lost']); shops = (lost - 1) if lost else 13
    t = (T_PLAY * int(r['plays']) + T_DISC * int(r['discards']) + T_SHOP * shops + T_REROLL * int(r['rerolls'])
         + T_SWAP * int(r.get('swaps') or 0) + T_RESTART)
    if compute:
        t += (sum(json.loads(r['dec_ms'])) + sum(json.loads(r['shop_ms']))) / 1000
    return t


def first_div(a, b):
    ta, tb = json.loads(a['timeline']), json.loads(b['timeline'])
    for x, y in zip(ta, tb):
        if x != y:
            kind = 'shop' if x[1] in ('buy', 'reroll', 'swap') or y[1] in ('buy', 'reroll', 'swap') else 'play/discard'
            return x[0], kind, x[1:], y[1:]
    return None, 'same', None, None


def main():
    path = sys.argv[1]
    dst = sys.argv[sys.argv.index('--out') + 1] if '--out' in sys.argv else path.replace('.csv', '_report.txt')
    rows = list(csv.DictReader(open(path, encoding='utf-8-sig')))
    by = defaultdict(dict)
    for r in rows:
        by[(r['preset'], r['arm'])][int(r['seed'])] = r
    presets = [p for p in ('afu', 'rose', 'erge') if any(k[0] == p for k in by)]
    arms = sorted({k[1] for k in by}, key=lambda a: (a[0], a))
    say(f'# {path}')
    for p in presets:
        seeds = sorted(set.intersection(*[set(by[(p, a)]) for a in arms if (p, a) in by]))
        n = len(seeds)
        say(f'\n## {p}（{n} 个配对种子）')
        say('| 方案 | 通关率 | 95% 区间 | 对 A 差值 [95%] | 对 A 救回/回退 (p) | 对 B 差值 [95%] | 对 B 救回/回退 (p) | 输在1–3/4–6/7–13/14 | 每次通关耗时 | 决策 ms 均值/P95 | 商店 ms P95 | 卖卡/局 | 刷新/局 |')
        say('|---|---|---|---|---|---|---|---|---|---|---|---|---|')
        A = by.get((p, 'A')); B = by.get((p, 'B'))
        for a in arms:
            if (p, a) not in by: continue
            X = by[(p, a)]; w = sum(X[s]['lost'] == '0' for s in seeds); lo, hi = wilson(w, n)
            cells = []
            for ref in (A, B):
                if ref is None or ref is X:
                    cells += ['—', '—']; continue
                r, g, d, l, h = paired(ref, X, seeds)
                cells += [f'{d:+.1%} [{l:+.1%}, {h:+.1%}]', f'{len(r)}/{len(g)} ({sign_p(len(r), len(g)):.2g})']
            L = Counter(int(X[s]['lost']) for s in seeds if X[s]['lost'] != '0')
            band = '/'.join(str(sum(v for k, v in L.items() if a_ <= k <= b_)) for a_, b_ in ((1, 3), (4, 6), (7, 13), (14, 14)))
            t = sum(attempt_secs(X[s]) for s in seeds) / max(w, 1) / 60
            dm = sorted(x for s in seeds for x in json.loads(X[s]['dec_ms'])); sm = sorted(x for s in seeds for x in json.loads(X[s]['shop_ms']))
            q = lambda v, f: v[min(len(v) - 1, int(f * len(v)))] if v else 0
            say(f'| {a} | {w / n:.1%} | {lo:.1%}–{hi:.1%} | {cells[0]} | {cells[1]} | {cells[2]} | {cells[3]} | {band} | {t:.1f} 分 | '
                f'{sum(dm) / max(len(dm), 1):.0f}/{q(dm, .95)} | {q(sm, .95)} | '
                f'{sum(int(X[s].get("swaps") or 0) for s in seeds) / n:.2f} | {sum(int(X[s]["rerolls"]) for s in seeds) / n:.2f} |')
        # regressions vs B (the opt-in strategy users would switch from) and vs A
        for refname in ('B', 'A'):
            ref = by.get((p, refname))
            if ref is None: continue
            say(f'\n### {p}：各方案相对 {refname} 的回退（{refname} 通关、方案失败）')
            for a in arms:
                if a in ('A', 'B') or (p, a) not in by: continue
                X = by[(p, a)]
                _, g, *_ = paired(ref, X, seeds)
                kinds = Counter(); rounds = Counter(); lostr = Counter()
                for s in g:
                    rnd, kind, _, _ = first_div(ref[s], X[s])
                    kinds[kind] += 1; rounds[rnd] += 1; lostr[int(X[s]['lost'])] += 1
                say(f'- {a}：回退 {len(g)} 局；首次分歧类型 {dict(kinds)}；首次分歧回合 {dict(sorted(rounds.items(), key=lambda x: (x[0] is None, x[0] or 0)))}；'
                    f'输在回合 {dict(sorted(lostr.items()))}；种子 {g}')
    open(dst, 'w', encoding='utf8').write('\n'.join(out) + '\n')


if __name__ == '__main__':
    main()
