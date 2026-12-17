"""Compare live runs with simulator arms: knowers and money at the start of rounds 4/7/10/14, failure rounds.
  python research/live/live_vs_sim.py research/results/holdout_v2params.csv afu
Live: knowers at a round start = names in the first hand event of that round; money = last shop money before it.
Sim: experiments.py columns 'knowers' / 'money' (recorded at each round start, after the previous shop)."""
import csv, json, glob, sys
from collections import Counter
from pathlib import Path
HERE = Path(__file__).resolve().parent

def live():
    out = []
    for f in sorted(glob.glob(str(HERE / 'runs' / '*.jsonl'))):
        rows = [json.loads(l) for l in open(f, encoding='utf8')]
        end = [r for r in rows if r['event'] == 'run_end'][-1]
        k, m, last_money = {}, {}, 5
        for r in rows:
            if r['event'] == 'shop_screen' and not r.get('duplicate') and r['money'] is not None:
                last_money = r['money']
            if r['event'] == 'hand':
                rd = int(r['round'].split('/')[0])
                if rd not in k:
                    k[rd] = len(r['knowers']); m[rd] = last_money if rd > 1 else 5
        lost = 0 if end['result'] == 'win' else int(str(end['last_round']).split('/')[0])
        out.append(dict(lost=lost, k=k, m=m))
    return out

def sim(path, preset, policy):
    out = []
    for r in csv.DictReader(open(path, encoding='utf-8-sig')):
        if r['preset'] != preset or r['policy'] != policy: continue
        ks = list(map(int, r['knowers'].split())); ms = list(map(int, r['money'].split()))
        out.append(dict(lost=int(r['lost']), k={i + 1: v for i, v in enumerate(ks)}, m={i + 1: v for i, v in enumerate(ms)}))
    return out

def row(name, runs):
    def avg(key, rd):
        v = [r[key][rd] for r in runs if rd in r[key]]
        return f'{sum(v)/len(v):.1f}' if v else '-'
    wins = sum(r['lost'] == 0 for r in runs)
    st = Counter('1-6' if 0 < r['lost'] <= 6 else '7-10' if 0 < r['lost'] <= 10 else '11-14' for r in runs if r['lost'])
    return (f"| {name} | {len(runs)} | {wins/len(runs):.0%} | {st['1-6']/len(runs):.0%} / {st['7-10']/len(runs):.0%} / {st['11-14']/len(runs):.0%} | "
            + ' | '.join(f"{avg('k', rd)} / {avg('m', rd)}" for rd in (4, 7, 10, 14)) + ' |')

if __name__ == '__main__':
    path, preset = sys.argv[1], sys.argv[2]
    print('| 来源 | 局数 | 胜率 | 输在 1–6 / 7–10 / 11–14 | 第4回合 知情者/钱 | 第7回合 | 第10回合 | 第14回合 |')
    print('|---|---|---|---|---|---|---|---|')
    print(row('实机 (live_full)', live()))
    pols = sorted({r['policy'] for r in csv.DictReader(open(path, encoding='utf-8-sig'))})
    for p in pols:
        print(row('模拟 ' + p, sim(path, preset, p)))
