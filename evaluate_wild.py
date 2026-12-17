"""Compare chasing flushes and adding a persistent wildcard. Offline only."""
import argparse
from collections import Counter
import csv
from itertools import combinations
from multiprocessing import Pool

import advise
import evaluate_mc as mc
import evaluate_resale as resale
import simulate


def flush(hand, st, wild, seal):
    """Keep physical cards unique. Only use distinct ranks for the wildcard estimate."""
    best = None
    alliance = any(k['name']=='同盟' for k in st['knowers'])
    group = {'R':'M','F':'S'} if alliance else {}
    for ix in combinations(range(len(hand)),5):
        cards = [hand[i] for i in ix]
        if len(set(c[0] for c in cards)) != 5:
            continue
        for suit in 'MRSF':
            off = [c for c in cards if group.get(c[1],c[1]) != group.get(suit,suit)]
            new = [c for c in off if c != wild]
            if not off or len(new)>int(seal):
                continue
            transformed = [c[0]+suit if c in off else c for c in cards]
            result = advise.evaluate(transformed,st,discards=st['disc'])
            if result['牌型'] not in ('同族','族中秘闻'):
                continue
            if best is None or result['分数']>best[0]:
                best = result['分数'],[i+1 for i in ix],result,next(iter(new),None)
    return best


class Trial(resale.Trial):
    rate = 0

    def extra_purchase(self,shop):
        if super().extra_purchase(shop):
            return True
        if self.wild or self.st['seals'] or self.money<8 or self.rnd>5:
            return False
        for i,item in enumerate(shop):
            if item and item['name']=='炼金' and item['price']==3:
                self.offer = True
                if not self.enable:
                    return False
                self.money -= 3
                self.st['seals'].append('炼金')
                shop[i] = None
                self.bought = self.rnd
                return True
        return False

    def decide(self, hand, st, need):
        if not self.chase and not self.st['seals'] and self.wild not in hand:
            return mc.plan(hand,st,need,self.stats)
        choices = advise.solve(hand,st,discards=st['disc'])
        best = choices[0]
        if best['分数']>=need:
            return 'play',best['位置'],best
        if self.st['seals'] or self.wild in hand:
            move = flush(hand,st,self.wild,bool(self.st['seals']))
            if move and move[0]>best['分数']:
                _,idx,self.pending,new = move
                if new:
                    self.st['seals'].pop()
                    self.wild = new
                self.uses += 1
                return 'play',idx,self.pending
        if self.chase:
            natural = next((c for c in choices if c['牌型'] in ('同族','族中秘闻')),None)
            if natural and natural['分数']>=best['分数']:
                return 'play',natural['位置'],natural
            if not natural and st['disc']>1 and best['分数']*st['plays']<need:
                _,suits = mc.groups(hand,'同盟' in st['owned'])
                keep = max(suits.values(),key=lambda v:(len(v),sum(map(advise.val,v))))
                drop = [i for i,c in reversed(list(enumerate(hand,1))) if c not in keep and c!=self.wild][:5]
                if drop:
                    return 'discard',drop,best
        return mc.plan(hand,st,need,self.stats)

    def score_play(self,chosen):
        if self.pending:
            result,self.pending = self.pending,None
            return result
        return super().score_play(chosen)


def run(seed):
    cfg = simulate.parser().parse_args([])
    cfg.targets = mc.TARGETS
    cfg.plays,cfg.disc,cfg.hand,cfg.slots = 3,3,8,6
    cfg.money,cfg.income,cfg.reroll = 5,3,4
    def play(chase,enable):
        t = Trial(cfg,seed,'baseline')
        t.policy,t.sell,t.possible = 'budget',False,False
        t.extra,t.buys,t.trades = [],[],[]
        t.stats,t.offer,t.enable,t.chase = Counter(),False,enable,chase
        t.wild,t.pending,t.bought,t.uses = None,None,0,0
        return t.play()['lost_at'] or 0,t
    row = [seed]
    for chase in (False,True):
        before,t = play(chase,False)
        after,u = play(chase,True) if t.offer else (before,t)
        row.extend([before,after,u.bought,u.uses])
    return row


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--seed',type=int,default=200)
    p.add_argument('--runs',type=int,default=600)
    p.add_argument('--jobs',type=int,default=4)
    p.add_argument('--out',default='wild.csv')
    a = p.parse_args()
    with Pool(a.jobs) as pool,open(a.out,'w',encoding='utf-8-sig',newline='') as f:
        writer = csv.writer(f)
        writer.writerow('seed base wild bought uses chase combined bought_chase uses_chase'.split())
        for row in pool.imap_unordered(run,range(a.seed,a.seed+a.runs)):
            writer.writerow(row)
            f.flush()
