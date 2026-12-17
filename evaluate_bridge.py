"""Paired offline trials for emergency purchases and whole-lineup substitutions."""
import argparse
import csv
from collections import Counter
from multiprocessing import Pool

import evaluate_extra as extra
import evaluate_lineup as lineup
import evaluate_mc as mc
import evaluate_resale as resale
import market
import shop_policy
import simulate


def choose(st, shop, money, rnd, targets, size, allow_trade, threshold=.70):
    """Compare lineups on the same independent hands, with no future draws."""
    held = st['knowers']
    full = len(held) >= st['slots']
    if rnd < 3 or rnd >= len(targets) or (not full and rnd == len(targets)-1):
        return
    swaps = [(i,resale.refund(k)) for i,k in enumerate(held)
             if allow_trade and rnd >= 5 and resale.refund(k) is not None]
    if not full:
        swaps = [(None,0)]
    if not swaps:
        return
    test = dict(st, slots=st['slots']+int(full))
    rows = market.offers(test,simulate.screen(shop),weights=lineup.POOL)
    candidates = []
    for _,name,x,y,rec in rows:
        if not rec or name in ('白银生长','特权','辐射'):
            continue
        slot = simulate.SLOTS.index((x,y))
        cost = shop[slot]['price']
        for i,credit in swaps:
            if not 1<=cost<=min(18,money+credit):
                continue
            after = [k for j,k in enumerate(held) if i!=j]+[rec]
            candidates.append((slot,i,credit,cost,rec,after))
    if not candidates:
        return
    hands = shop_policy.probes(size,st['max_plays'],st['max_disc'],st.get('no_face',False))
    target = targets[rnd]
    def value(cards):
        return shop_policy.coverage(dict(st,knowers=cards),hands,target)
    base = value(held)
    if base >= (.97 if full else threshold):
        return
    margin = 0
    best = None
    for slot,i,credit,cost,rec,after in candidates:
        projected = value(after)
        lost_interest = max(0,min(5,money//5)-min(5,(money+credit-cost)//5))
        hurdle = (.04 if full else .02)+.005*(cost-credit)+.01*lost_interest
        if base < .6:
            hurdle *= .5
        improvement = projected-base-hurdle
        if improvement>margin:
            margin = improvement
            best = slot,i,credit,rec,base,projected
    return best


class Trial(lineup.Trial):
    def extra_purchase(self,shop):
        if self.rnd == len(self.cfg.targets)-1 and len(self.st['knowers'])<self.st['slots']:
            return super().extra_purchase(shop)
        if extra.Trial.extra_purchase(self,shop):
            return True
        if self.rnd in self.changed:
            return False
        choice = choose(self.st,shop,self.money,self.rnd,self.cfg.targets,self.hand_size(),self.sell,self.threshold)
        if not choice:
            return False
        slot,i,credit,rec,base,projected = choice
        item = shop[slot]
        status = market.sale_status(item)
        if status is None and self.rate:
            status = self.eligibility.random()<self.rate
        rec.update(paid=item['price'],sellable=status)
        old = None
        if i is not None:
            old = self.st['knowers'].pop(i)['name']
            self.st['owned'].remove(old)
        self.st['knowers'].append(rec)
        self.st['owned'].append(rec['name'])
        self.money += credit-item['price']
        shop[slot] = None
        self.changed.add(self.rnd)
        self.events.append((self.rnd,old,rec['name'],item['price'],credit,round(base,3),round(projected,3)))
        return True


def run(args):
    seed,rate,threshold,screens = args
    cfg = simulate.parser().parse_args([])
    cfg.targets = mc.TARGETS
    cfg.shop_screens = screens
    cfg.plays,cfg.disc,cfg.hand,cfg.slots = 3,3,8,6
    cfg.money,cfg.income,cfg.reroll = 5,3,4
    def play(sell, cls=Trial):
        t = cls(cfg,seed,'baseline')
        t.policy,t.policy_mode,t.rate,t.sell,t.possible = 'budget','late',rate,sell,False
        t.extra,t.buys,t.trades,t.counts,t.topups = [],[],[],[],[]
        t.threshold = threshold
        t.changed,t.events = set(),[]
        stats = Counter()
        t.decide = lambda cards,st,need: mc.plan(cards,st,need,stats)
        return t.play()['lost_at'] or 0,t
    after,t = play(True)
    before = play(False)[0] if any(r[1] for r in t.events) else after
    base,b = play(False,lineup.Trial)
    return seed,before,after,t.events,base,b.counts[-1],t.counts[-1]


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--seed',type=int,default=200)
    p.add_argument('--runs',type=int,default=600)
    p.add_argument('--threshold',type=float,default=.70)
    p.add_argument('--rate',type=float,default=.5)
    p.add_argument('--jobs',type=int,default=4)
    p.add_argument('--screens',help='JSON array of observed four-item shop screens')
    p.add_argument('--out',default='bridge.csv')
    args = p.parse_args()
    if not 0<=args.rate<=1 or not 0<=args.threshold<=1:
        p.error('invalid rate or threshold')
    screens = None
    if args.screens:
        import json
        with open(args.screens,encoding='utf-8-sig') as f:
            screens = json.load(f)
        if not isinstance(screens,list) or not screens or not all(
            isinstance(row,list) and len(row)==4 and all(isinstance(n,str) and n for n in row)
            for row in screens):
            p.error('expected nonempty list of four-item shop screens')
    with Pool(args.jobs) as pool,open(args.out,'w',encoding='utf-8-sig',newline='') as f:
        w = csv.writer(f)
        w.writerow(['seed','buy_only','lost','events','baseline','base_count','final_count'])
        for row in pool.imap_unordered(run,[(s,args.rate,args.threshold,screens) for s in range(args.seed,args.seed+args.runs)]):
            w.writerow(row)
            f.flush()
