"""Compare early temporary knowers with and without selling. Offline only."""
from collections import Counter
import argparse
import csv
from multiprocessing import Pool
import evaluate_mc as mc
import market
import simulate


def temporary(st, shop, money, rnd):
    if rnd > 3 or len(st['knowers']) >= min(2, st['slots']):
        return None
    held = {k['name'] for k in st['knowers']}
    options = []
    for i, item in enumerate(shop):
        if not item or item['price'] not in range(1, min(money,5)+1):
            continue
        name = item['name']
        if name in held or name not in market.WEIGHTS or market.sale_status(item) is not True:
            continue
        if name not in ('长风之冠','血蔷之冠','霜雪之冠','金月之冠','血亲之冠',
                        '首秀','偶合之冠','偶数至上','奇数至上'):
            continue
        if st.get('no_face') and name=='首秀':
            continue
        options.append((market.WEIGHTS[name],-item['price'],-i))
    if options:
        w,_,idx = max(options)
        name = shop[-idx]['name']
        return -idx,dict(id='named',name=name,temporary=True,weight=w,sellable=True)


def replacement(st, shop, money, rnd):
    if rnd < 5 or len(st['knowers']) != st['slots']:
        return None
    candidates = [(k['weight'],i) for i,k in enumerate(st['knowers'])
                  if k.get('temporary') and market.sale_status(k) is True]
    if not candidates:
        return None
    weight, sell = min(candidates)
    # Allow a new offer to be scored without losing duplicate checks.
    test = dict(st,slots=st['slots']+1)
    for w,name,x,y,rec in market.offers(test,simulate.screen(shop)):
        if rec and w>=weight+3:
            i = simulate.SLOTS.index((x,y))
            if market.affordable(w,shop[i]['price'],money,rec):
                return sell,i,rec


class Trial(mc.Trial):
    mode = 'early'

    def extra_purchase(self,shop):
        if self.mode != 'early' and self.rnd < 3:
            return False
        if self.mode == 'emergency' and self.rnd == 3 and self.st['knowers']:
            return False
        choice = temporary(self.st,shop,self.money,self.rnd)
        if choice:
            i,rec = choice
            self.buys.append((self.rnd,rec['name']))
        else:
            trade = replacement(self.st,shop,self.money,self.rnd)
            if not trade:
                return False
            self.possible = True
            if not self.sell:
                return False
            sell,i,rec = trade
            old = self.st['knowers'].pop(sell)
            self.st['owned'].remove(old['name'])
            self.trades.append((self.rnd,old['name'],rec['name']))
        # Do not assume any resale proceeds.
        self.money -= shop[i]['price']
        shop[i] = None
        self.st['knowers'].append(rec)
        self.st['owned'].append(rec['name'])
        return True


def run(pair):
    seed,plays,mode = pair
    cfg = simulate.parser().parse_args([])
    cfg.targets = mc.TARGETS
    cfg.plays,cfg.disc,cfg.hand,cfg.slots = plays,3,8,9-plays
    cfg.money,cfg.income,cfg.reroll = (5 if plays==3 else 15),3,4
    def play(sell):
        t = Trial(cfg,seed,'baseline')
        t.mode = mode
        stats = Counter()
        t.decide = lambda cards,st,need: mc.plan(cards,st,need,stats)
        t.sell,t.possible,t.buys,t.trades = sell,False,[],[]
        lost = t.play()['lost_at'] or 0
        return lost,t
    no_sale,t = play(False)
    with_sale,v = play(True) if t.possible else (no_sale,t)
    return seed,plays,no_sale,with_sale,t.buys,v.trades


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',default='temporary.csv')
    parser.add_argument('--runs',type=int,default=200)
    parser.add_argument('--jobs',type=int,default=4)
    parser.add_argument('--mode',choices=['early','emergency','third'],default='early')
    args=parser.parse_args()
    with Pool(args.jobs) as workers,open(args.out,'w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f)
        w.writerow('seed plays buy_only buy_sell buys trades'.split())
        for row in workers.imap_unordered(run,[(i,p,args.mode) for i in range(args.runs) for p in (3,4)]):
            w.writerow(row)
            f.flush()
