"""Paired stress tests. No game access. Use --log to select one complete target sequence."""
import argparse
from collections import Counter
import json
from multiprocessing import Pool
from pathlib import Path
import random
import re
import simulate
from target_guard import confirmed_target

CASES = ('baseline','target_noise','verified_reads','correlated_reads','no_play_bonus','shop_outage','late_spike')


def tracks(path):
    """Each key is a whole observed curve. Never stitch different runs together."""
    found = Counter()
    rows = {}
    total = None
    for raw in Path(path).read_text(encoding='utf-8-sig', errors='replace').splitlines():
        text = re.sub(r'^\d\d:\d\d:\d\d ', '', raw)
        if text.startswith(('开新局', '失败，重新挑战','单局结束','通关')):
            rows = {}
        m = re.match(r'(\d+)/(\d+) \d+ / (\d+) 出弃 ', text)
        if not m:
            continue
        rnd, n, target = map(int, m.groups())
        if total != n or (rnd == 1 and len(rows)>1):
            rows = {}
        total = n
        if not 1 <= rnd <= n:
            continue
        rows.setdefault(rnd,Counter())[target] += 1
        if rnd == n and len(rows)==n:
            curve = tuple(rows[i].most_common(1)[0][0] for i in range(1,n+1))
            if min(curve)>=100 and list(curve)==sorted(curve):
                found[curve] += 1
            rows = {}
    return found


class Trial(simulate.Run):
    def __init__(self,cfg,seed,case):
        super().__init__(cfg,seed)
        self.st['offline_eval'] = True
        self.seed, self.case = seed, case
        self.errors = self.unresolved = 0

    def stream(self,kind):
        return random.Random(f'{self.seed}/{self.rnd}/{kind}')

    def round(self,rnd,total,opp):
        self.rnd = rnd
        self.rng = self.stream('deck')
        return super().round(rnd,total,opp)

    def misread(self,opp):
        if self.case not in ('target_noise','verified_reads','correlated_reads'):
            return opp
        self.rng = self.stream('ocr')
        read = super().misread
        first = read(opp)
        self.errors += int(first != opp)
        if self.case == 'target_noise':
            return first
        repeated = self.case == 'correlated_reads' and self.stream('repeat').random() < .5
        def again():
            return first if repeated else read(opp)
        # The full-screen OCR is an independent additional observation.
        full = str(read(opp))
        value = confirmed_target(first,again,getattr(self,'previous',None),full)
        self.previous = value
        if value is None:
            self.unresolved += 1
            return 0  # Run stops before playing a hand when me >= seen.
        return value

    def shop(self):
        self.rng = self.stream('shop')
        if self.case == 'shop_outage' and 3 <= self.rnd <= 5:
            return
        super().shop()


def pair(args):
    cfg, seed = args
    import copy
    data = {}
    for case in CASES:
        c = copy.copy(cfg)
        if case == 'no_play_bonus':
            c.per_play = 0
        if case == 'late_spike':
            c.targets = [round(t*1.25) if i >= len(c.targets)-3 else t for i,t in enumerate(c.targets)]
        trial = Trial(c,seed,case)
        result = trial.play()
        data[case] = (result['lost_at'],result.get('aborted',False),trial.errors,trial.unresolved)
    return seed,data


def summarize(results):
    report = {}
    for case in CASES:
        rows = [r[case] for _,r in results]
        losses = Counter(x[0] for x in rows if x[0])
        regressions = [s for s,r in results if not r['baseline'][0] and r[case][0]]
        report[case] = dict(wins=len(rows)-sum(losses.values()), runs=len(rows),
            stopped=sum(x[1] for x in rows), misreads=sum(x[2] for x in rows),
            unconfirmed=sum(x[3] for x in rows), losses=dict(sorted(losses.items())),
            lost_vs_baseline=len(regressions), example_seeds=regressions[:5])
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--log',required=True)
    p.add_argument('--last',type=int)
    p.add_argument('--rounds',type=int,default=14)
    p.add_argument('-n',type=int,default=100)
    p.add_argument('-j',type=int,default=4)
    p.add_argument('--seed',type=int,default=0)
    p.add_argument('--misread',type=float,default=.05)
    p.add_argument('--out',required=True)
    args=p.parse_args()
    curves=tracks(args.log)
    candidates=[v for v in curves if len(v)==args.rounds and (args.last is None or v[-1]==args.last)]
    if len(candidates)!=1:
        p.error(f'需要唯一完整目标序列。发现 {list(curves)}')
    if not 0<=args.misread<=1 or min(args.n,args.j)<1:
        p.error('invalid sample size, workers or probability')
    cfg=simulate.parser().parse_args([])
    cfg.targets=list(candidates[0])
    cfg.plays,cfg.disc,cfg.hand,cfg.slots=4,3,10,4
    cfg.money,cfg.reroll,cfg.income,cfg.per_play=5,4,3,1
    cfg.misread=args.misread
    tasks=[(cfg,args.seed+i) for i in range(args.n)]
    with Pool(args.j) as workers:
        results=workers.map(pair,tasks,chunksize=2)
    doc=dict(seed=args.seed,targets=cfg.targets,misread=args.misread,scenarios=summarize(results))
    Path(args.out).write_text(json.dumps(doc,indent=2),encoding='utf8')
    for k,v in doc['scenarios'].items():
        print(k,v['wins'],v['stopped'],v['example_seeds'])


if __name__=='__main__':
    main()
