"""Offline paired experiment. No access to the simulator's future deck."""
import argparse
from collections import Counter
import csv
from multiprocessing import Pool
import time

import simulate
import strategy
from evaluate_scenarios import Trial

TARGETS = [150,225,300,1500,2250,3000,4000,6000,8000,10000,15000,20000,25000,37500]


from rollout import (order, unseen, groups, proposals, gain, candidates, kicker_moves,
                     search, preserves_flush_draw, plan)


def paired(arg):
    seed, plays = arg
    cfg = simulate.parser().parse_args([])
    cfg.targets = TARGETS
    cfg.plays, cfg.disc, cfg.hand, cfg.slots = plays, 3, 8, 9-plays
    cfg.money, cfg.income, cfg.reroll = (5 if plays==3 else 15), 3, 4
    stats = Counter()
    times = []
    def decide(cards,st,need):
        start = time.perf_counter()
        result = plan(cards,st,need,stats)
        times.append(time.perf_counter()-start)
        return result
    old_trial = Trial(cfg,seed,'baseline')
    old_times = []
    def timed_base(cards,st,need):
        start = time.perf_counter()
        result = strategy.plan(cards,st,need)
        old_times.append(time.perf_counter()-start)
        return result
    old_trial.decide = timed_base
    old = old_trial.play()['lost_at']
    trial = Trial(cfg,seed,'baseline')
    trial.decide = decide
    new = trial.play()['lost_at']
    return (seed,plays,old or 0,new or 0,stats['searches'],stats['samples'],
            stats['switches'],len(times),round(sum(times),3),round(max(times),3),len(old_times),round(sum(old_times),3))


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--runs',type=int,default=20)
    p.add_argument('--seed',type=int,default=0)
    p.add_argument('--jobs',type=int,default=4)
    p.add_argument('--out',default='mc.csv')
    args = p.parse_args()
    with Pool(args.jobs) as workers, open(args.out,'w',newline='',encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        writer.writerow('seed plays old_loss_round new_loss_round searches samples switches decisions total_seconds max_seconds old_decisions old_seconds'.split())
        tasks = [(i,p) for i in range(args.seed,args.seed+args.runs) for p in (3,4)]
        for row in workers.imap_unordered(paired,tasks):
            writer.writerow(row)
            f.flush()
