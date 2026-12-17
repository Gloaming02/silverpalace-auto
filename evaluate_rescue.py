"""Offline last-play rescue experiment. No resales, no future draws."""
import argparse
import csv
from collections import Counter
from multiprocessing import Pool

import advise
import evaluate_mc as mc
import evaluate_resale as resale
import simulate


class Trial(resale.Trial):
    rate = 0

    def extra_purchase(self, shop):
        if super().extra_purchase(shop):
            return True
        if self.rnd > 5 or self.st['seals'] or self.used:
            return False
        if self.targeted and (self.rnd != 3 or len(self.st['knowers']) > 1):
            return False
        for i,item in enumerate(shop):
            if not item or item['name'] not in ('升格','赋权') or item['price'] != 3:
                continue
            if self.money < self.reserve+3:
                continue
            self.offer = True
            if not self.enable:
                return False
            self.money -= 3
            self.st['seals'].append(item['name'])
            self.purchase = (self.rnd,item['name'])
            shop[i] = None
            return True
        return False

    def decide(self, hand, st, need):
        if st['seals'] and st['plays']==1 and st['disc']==0:
            choices = advise.solve(hand,st,discards=0)
            if choices[0]['分数'] < need:
                for move in choices:
                    if len(move['计分牌']) < 2:
                        continue
                    blue,red = move['传闻'],move['可信度']
                    total = int((blue+60)*red if st['seals'][0]=='升格' else blue*(red+8))
                    if total >= need:
                        self.used = (self.rnd,need,choices[0]['分数'],total)
                        self.rescue = total
                        st['seals'].pop()
                        return 'play',move['位置'],move
        return mc.plan(hand,st,need,self.stats)

    def score_play(self, chosen):
        got = super().score_play(chosen)
        if self.rescue:
            got['分数'] = self.rescue
            self.rescue = 0
        return got


def run(args):
    seed,reserve,targeted = args
    cfg = simulate.parser().parse_args([])
    cfg.targets = mc.TARGETS
    cfg.plays,cfg.disc,cfg.hand,cfg.slots = 3,3,8,6
    cfg.money,cfg.income,cfg.reroll = 5,3,4

    def play(enable):
        t = Trial(cfg,seed,'baseline')
        t.targeted = targeted
        t.policy,t.sell,t.possible = 'budget',False,False
        t.extra,t.buys,t.trades = [],[],[]
        t.stats,t.offer,t.enable,t.reserve = Counter(),False,enable,reserve
        t.used,t.purchase,t.rescue = (),(),0
        return t.play()['lost_at'] or 0,t

    before,t = play(False)
    after,u = play(True) if t.offer else (before,t)
    return seed,before,after,u.purchase,u.used


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--seed',type=int,default=200)
    p.add_argument('--runs',type=int,default=600)
    p.add_argument('--jobs',type=int,default=4)
    p.add_argument('--reserve',type=int,choices=(0,5,10),default=5)
    p.add_argument('--targeted',action='store_true',help='only before the first spike with at most one knower')
    p.add_argument('--out',default='rescue.csv')
    a = p.parse_args()
    with Pool(a.jobs) as pool,open(a.out,'w',encoding='utf-8-sig',newline='') as f:
        writer = csv.writer(f)
        writer.writerow('seed before after purchase used'.split())
        for row in pool.imap_unordered(run,[(s,a.reserve,a.targeted) for s in range(a.seed,a.seed+a.runs)]):
            writer.writerow(row)
            f.flush()
