"""Summarize paired experiment CSVs from experiments.py.

  python research/compare.py research/results/a.csv [b.csv ...] --ref structured/late [--md out.md]

Arms are 'shop/policy'. For each preset: wins with 95% interval, failures by stage, and paired against --ref on the
same seeds: rescued (ref lost, arm won), regressed (ref won, arm lost), earlier loss among both-lost seeds.
Also mean knowers held at the start of rounds 4, 7, 10, 14 and mean money at round 7 and 14 (alive runs only).
"""
import argparse, csv, math
from collections import defaultdict


def wilson(k, n, z=1.96):
    if not n:
        return 0, 0
    p = k / n; d = 1 + z * z / n
    c = p + z * z / (2 * n); r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c - r) / d, (c + r) / d


def load(paths):
    rows = []
    for p in paths:
        with open(p, encoding='utf-8-sig') as f:
            rows += list(csv.DictReader(f))
    return rows


def summarize(rows, ref, seeds=None):
    data = defaultdict(dict)
    for r in rows:
        s = int(r['seed'])
        if seeds and not (seeds[0] <= s < seeds[1]):
            continue
        data[(r['preset'], f"{r['shop']}/{r['policy']}")][s] = r
    out = []
    for (preset, arm), runs in sorted(data.items()):
        base = data.get((preset, ref), {})
        common = sorted(set(runs) & set(base)) if base else sorted(runs)
        n = len(runs)
        wins = sum(r['lost'] == '0' for r in runs.values())
        lo, hi = wilson(wins, n)
        lost = [int(r['lost']) for r in runs.values() if r['lost'] != '0']
        early = sum(1 for x in lost if x <= 6); mid = sum(1 for x in lost if 7 <= x <= 10); late = sum(1 for x in lost if x >= 11)
        resc = sum(1 for s in common if base[s]['lost'] != '0' and runs[s]['lost'] == '0')
        regr = sum(1 for s in common if base[s]['lost'] == '0' and runs[s]['lost'] != '0')
        earlier = sum(1 for s in common if base[s]['lost'] != '0' and runs[s]['lost'] != '0'
                      and int(runs[s]['lost']) < int(base[s]['lost']))

        def at(field, rnd):
            vals = [int(v.split()[rnd - 1]) for v in (r[field] for r in runs.values()) if len(v.split()) >= rnd]
            return round(sum(vals) / len(vals), 2) if vals else ''
        full_end = [r for r in runs.values() if len(r['knowers'].split()) >= 14]
        slots = {'afu': 6, 'rose': 5}.get(preset, 6)
        out.append(dict(preset=preset, arm=arm, runs=n, wins=wins, rate=f'{wins / n:.1%}', ci=f'{lo:.1%}-{hi:.1%}',
                        lost_r1_6=early, lost_r7_10=mid, lost_r11_14=late,
                        paired=len(common) if base else '', rescued=resc if base else '', regressed=regr if base else '',
                        earlier_loss=earlier if base else '',
                        k_r4=at('knowers', 4), k_r7=at('knowers', 7), k_r10=at('knowers', 10), k_r14=at('knowers', 14),
                        full_at_r14=f"{sum(int(r['knowers'].split()[13]) >= slots for r in full_end)}/{len(full_end)}",
                        money_r7=at('money', 7), money_r14=at('money', 14)))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('csv', nargs='+')
    ap.add_argument('--ref', default='structured/late')
    ap.add_argument('--seeds', help='lo:hi filter')
    ap.add_argument('--md', help='append a markdown table to this file')
    a = ap.parse_args()
    seeds = tuple(map(int, a.seeds.split(':'))) if a.seeds else None
    out = summarize(load(a.csv), a.ref, seeds)
    cols = list(out[0].keys())
    lines = ['| ' + ' | '.join(cols) + ' |', '|' + '---|' * len(cols)]
    lines += ['| ' + ' | '.join(str(r[c]) for c in cols) + ' |' for r in out]
    print('\n'.join(lines))
    if a.md:
        with open(a.md, 'a', encoding='utf-8') as f:
            f.write(f"\n<!-- {' '.join(a.csv)} ref={a.ref} -->\n" + '\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
