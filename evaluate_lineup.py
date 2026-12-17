"""Offline six-slot shop comparisons with paired deck and shop seeds."""
import argparse
import csv
from collections import Counter
from multiprocessing import Pool

import evaluate_mc as mc
import evaluate_resale as resale
import market
import simulate

# Each group lists cards whose effects benefit from the same scoring hands.
GROUPS = [
    set('同盟 同乐之冠 血亲之冠 亲与爱 同心拉格'.split()),
    set('加冕 安可 上流阶层 首秀'.split()),
    set('跳跃 顺与从 流淌之冠 承继之冠 五月拉格'.split()),
    set('默契之冠 镜中之冠 双料拉格 烟熏拉格'.split()),
    set('二进之冠 孪生之冠 双射之冠 双子之冠 琥珀拉格'.split()),
]
POOL = dict.fromkeys(set(market.WEIGHTS) | set(resale.extra.EXTRA), 18)


def priority(name, rec, owned, left):
    if name == '苦修':
        score = min(13,3*(left-1))
    elif name == '白银生长':
        score = min(10,2*(left-1))
    elif name in ('双射之冠','饱和集'):
        score = min(15,(8 if name=='双射之冠' else 5)+2*(left-1))
    else:
        score = market.WEIGHTS.get(name,resale.extra.EXTRA.get(name,0))
    if any(name in g and g & owned for g in GROUPS):
        score += 5
    if name == '弃子之冠' and '辐射' in owned:
        score = 0
    if '同谋' in owned and score:
        score += 3
    return score + 5*bool(rec.get('blue')) + 3*bool(rec.get('red')) + 6*bool(rec.get('joy'))


class Trial(resale.Trial):
    def round(self,rnd,total,opp):
        self.counts.append(len(self.st['knowers']))
        score = super().round(rnd,total,opp)
        if rnd == total:
            self.finish = (score,self.st['plays'])
        return score

    def extra_purchase(self,shop):
        if super().extra_purchase(shop):
            return True
        if self.policy_mode != 'late' or self.rnd != len(self.cfg.targets)-1:
            return False
        if len(self.st['knowers'])>=self.st['slots'] or self.money>=market.REROLL_MIN:
            return False
        ranked = []
        for _,n,x,y,rec in market.offers(self.st,simulate.screen(shop),weights=POOL):
            if not rec or n in ('辐射','白银生长','特权','奇数至上','偶数至上'):
                continue
            i = simulate.SLOTS.index((x,y))
            cost = shop[i]['price']
            if not 1<=cost<=min(self.money,18):
                continue
            score = priority(n,rec,set(self.st['owned']),1)
            if score>=5:
                ranked.append((score,-cost,i,n,rec))
        if not ranked:
            return False
        _,negative_cost,i,n,rec = max(ranked)
        self.st['knowers'].append(rec)
        self.st['owned'].append(n)
        self.money += negative_cost
        shop[i] = None
        self.topups.append(n)
        return True

    def shop_rows(self,shop):
        rows = super().shop_rows(shop)
        if self.policy_mode in ('base','late') or self.st['slots']!=6:
            return rows
        left = len(self.cfg.targets)-self.rnd
        combo = self.policy_mode=='combo'
        owned = set(self.st['owned'])
        known = {r[1] for r in rows}
        if combo and left<=2:
            rows = [r for r in rows if r[1] not in ('苦修','双射之冠','饱和集')]
            known = {r[1] for r in rows}
        for _,n,x,y,rec in market.offers(self.st,simulate.screen(shop),weights=POOL):
            if not rec or n in known:
                continue
            item = shop[simulate.SLOTS.index((x,y))]
            cost = item['price']
            p = priority(n,rec,owned,left)
            if combo:
                if p < (7 if left<=2 else 11):
                    continue
                w = max(10,p)
            else:
                if self.rnd>5 or cost>6 or n=='白银生长':
                    continue
                w = 10
            status = market.sale_status(item)
            if status is None and self.rate:
                status = item['sellable'] = self.eligibility.random()<self.rate
            rec.update(paid=cost,sellable=status,priority=p)
            rows.append((w,n,x,y,rec))
        return sorted(rows,key=lambda r:-r[0])


def run(args):
    seed,mode,rate = args
    cfg = simulate.parser().parse_args([])
    cfg.targets = mc.TARGETS
    cfg.plays,cfg.disc,cfg.hand,cfg.slots = 3,3,8,6
    cfg.money,cfg.income,cfg.reroll = 5,3,4
    def play(sell):
        t = Trial(cfg,seed,'baseline')
        t.policy,t.rate,t.sell,t.possible = 'budget',rate,sell,False
        t.extra,t.buys,t.trades,t.counts = [],[],[],[]
        t.topups = []
        t.finish,t.policy_mode = (None,None),mode
        stats = Counter()
        t.decide = lambda cards,st,need: mc.plan(cards,st,need,stats)
        return t.play()['lost_at'] or 0,t
    before,t = play(False)
    after,u = play(True) if t.possible else (before,t)
    return [seed,mode,before,after,u.trades,*u.finish,u.topups,*u.counts, *([None]*(14-len(u.counts)))]


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--seed',type=int,default=200)
    p.add_argument('--runs',type=int,default=600)
    p.add_argument('--jobs',type=int,default=4)
    p.add_argument('--rate',type=float,default=.5)
    p.add_argument('--modes',nargs='+',choices=('base','fill','combo','late'),default=['base','fill','combo','late'])
    p.add_argument('--out',default='lineup.csv')
    args = p.parse_args()
    if not 0<=args.rate<=1:
        p.error('invalid rate')
    with Pool(args.jobs) as pool,open(args.out,'w',encoding='utf-8-sig',newline='') as f:
        w = csv.writer(f)
        w.writerow(['seed','mode','before','lost','trades','points','remaining','topups',*range(1,15)])
        for row in pool.imap_unordered(run,[(s,m,args.rate) for s in range(args.seed,args.seed+args.runs)
                                         for m in args.modes]):
            w.writerow(row)
            f.flush()
