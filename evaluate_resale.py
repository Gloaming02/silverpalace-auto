"""Offline edition-first purchases and conditional resale. No game input."""
import argparse
from collections import Counter
import csv
from multiprocessing import Pool

import evaluate_extra as extra
import evaluate_mc as mc
import market
import simulate

# Only the edition bonus is modeled for these additional cards.
BONUS_ONLY = set("三位之冠 挑剔 众者之冠 平民史观 高等教育 节律之冠 孤行之冠 公信之冠 混沌之冠 幸运之冠 稳定结构 奇巧之冠 强盗 笼络 衔尾之冠 偏爱之冠".split())
WEIGHTS = dict.fromkeys(BONUS_ONLY | set(extra.EXTRA) | set(market.WEIGHTS), 10)


def refund(card):
    paid = card.get('paid')
    if market.sale_status(card) is True and type(paid) is int and 1 <= paid <= 18:
        return paid // 2
    return None


class Trial(extra.Trial):
    def shop(self):
        self.eligibility = self.stream('resale')
        super().shop()

    def shop_rows(self, shop):
        rows = super().shop_rows(shop)
        if len(self.st['knowers']) < 3:
            known = {row[1] for row in rows}
            for _, name, x, y, rec in market.offers(self.st, simulate.screen(shop), weights=WEIGHTS):
                if rec and name not in known and ('blue' in rec or 'red' in rec):
                    rows.append((10, name, x, y, rec))
            rows.sort(key=lambda row: -row[0])
        for w, name, x, y, rec in rows:
            if not rec or w > 10 or any(k in rec for k in ('blue','red','joy')):
                continue
            item = shop[simulate.SLOTS.index((x,y))]
            status = market.sale_status(item)
            if status is None and self.rate:
                # Hypothetical eligibility, independent of deck and shop RNG.
                status = item['sellable'] = self.eligibility.random() < self.rate
            rec.update(paid=item['price'], sellable=status, priority=w)
        return rows

    def extra_purchase(self, shop):
        if super().extra_purchase(shop):
            return True
        held = self.st['knowers']
        if self.rnd < 5 or len(held) != self.st['slots']:
            return False
        options = sorted((k['priority'],i,refund(k)) for i,k in enumerate(held)
                         if 'priority' in k and refund(k) is not None)
        if not options:
            return False
        test = dict(self.st, slots=self.st['slots']+1)
        for w,name,x,y,rec in market.offers(test,simulate.screen(shop)):
            if not rec:
                continue
            slot = simulate.SLOTS.index((x,y))
            cost = shop[slot]['price']
            for priority,i,credit in options:
                if w < priority+3 or not market.affordable(w,cost,self.money+credit,rec):
                    continue
                self.possible = True
                if not self.sell:
                    return False
                old = held.pop(i)
                self.st['owned'].remove(old['name'])
                self.money += credit-cost
                shop[slot] = None
                held.append(rec)
                self.st['owned'].append(name)
                self.trades.append((self.rnd,old['name'],old['paid'],credit,name,cost))
                return True
        return False


def run(args):
    seed, plays, rate = args
    cfg = simulate.parser().parse_args([])
    cfg.targets = mc.TARGETS
    cfg.plays,cfg.disc,cfg.hand,cfg.slots = plays,3,8,9-plays
    cfg.money,cfg.income,cfg.reroll = (5 if plays==3 else 15),3,4

    def play(sell):
        t = Trial(cfg,seed,'baseline')
        t.policy,t.rate,t.sell,t.possible = 'budget',rate,sell,False
        t.extra,t.buys,t.trades = [],[],[]
        stats = Counter()
        t.decide = lambda cards,st,need: mc.plan(cards,st,need,stats)
        return t.play()['lost_at'] or 0,t

    before,t = play(False)
    after,u = play(True) if t.possible else (before,t)
    return seed,plays,rate,before,after,u.trades


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--seed',type=int,default=200)
    p.add_argument('--runs',type=int,default=600)
    p.add_argument('--jobs',type=int,default=4)
    p.add_argument('--plays',type=int,choices=(3,4),default=3)
    p.add_argument('--rate',type=float,default=0,help='assumed sellable fraction of unmarked offers')
    p.add_argument('--out',default='resale.csv')
    a = p.parse_args()
    if not 0 <= a.rate <= 1:
        p.error('rate must be between 0 and 1')
    with Pool(a.jobs) as pool,open(a.out,'w',encoding='utf-8-sig',newline='') as f:
        writer = csv.writer(f)
        writer.writerow('seed plays rate buy_only lost trades'.split())
        for row in pool.imap_unordered(run,[(s,a.plays,a.rate) for s in range(a.seed,a.seed+a.runs)]):
            writer.writerow(row)
            f.flush()
