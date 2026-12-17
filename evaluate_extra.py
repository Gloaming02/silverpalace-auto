"""Offline only. Try additional knowers after the usual purchases."""
import argparse
from collections import Counter
import csv
from multiprocessing import Pool
import evaluate_temporary as temp
import evaluate_mc as mc
import market
import simulate
import shop_policy

# Explicitly modeled by advise.evaluate or simulate.Run.income. Permanent buys.
EXTRA = {'镜中之冠':11,'同乐之冠':11,'互斥集':10,'弃子之冠':10,
         '承继之冠':9,'流淌之冠':10,'白银生长':10}


def pick(st,shop,money,rnd,mode):
    if rnd>3 or len(st['knowers'])>=2:
        return None
    if mode=='rescue' and (rnd!=3 or st['knowers']):
        return None
    choices=market.offers(st,simulate.screen(shop),weights=EXTRA)
    for w,n,x,y,rec in choices:
        i=simulate.SLOTS.index((x,y))
        cost=shop[i]['price']
        if n=='白银生长' and (rnd>2 or mode!='wide'):
            continue
        if mode!='wide' and rnd<3:
            continue
        if market.affordable(w,cost,money,rec):
            return i,rec


class Trial(temp.Trial):
    mode='third'
    def extra_purchase(self,shop):
        if self.policy == 'budget':
            result = shop_policy.choose(self.st, shop, self.money, self.rnd,
                                        self.cfg.targets, self.hand_size(), EXTRA)
        else:
            result = pick(self.st,shop,self.money,self.rnd,self.policy)
        if not result:
            return super().extra_purchase(shop)
        i,rec=result
        self.money-=shop[i]['price']
        shop[i]=None
        self.st['knowers'].append(rec)
        self.st['owned'].append(rec['name'])
        self.extra.append((self.rnd,rec['name']))
        return True


def run(args):
    if len(args) == 3:
        args = (*args, False)
    seed,plays,policy,kickers=args
    cfg=simulate.parser().parse_args([])
    cfg.targets=mc.TARGETS
    cfg.plays,cfg.disc,cfg.hand,cfg.slots=plays,3,8,9-plays
    cfg.money,cfg.income,cfg.reroll=(5 if plays==3 else 15),3,4
    t=Trial(cfg,seed,'baseline')
    t.policy=policy
    stats=Counter()
    t.decide=lambda cards,st,need: mc.plan(cards,st,need,stats,kickers=kickers)
    t.sell,t.possible,t.buys,t.trades,t.extra=True,False,[],[],[]
    return seed,plays,t.play()['lost_at'] or 0,t.extra


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--runs',type=int,default=200)
    p.add_argument('--kickers', action='store_true', help='consider non-scoring cards on pair plays')
    p.add_argument('--seed',type=int,default=0)
    p.add_argument('--jobs',type=int,default=4)
    p.add_argument('--policy',choices=['wide','third','rescue','budget'],default='wide')
    p.add_argument('--out',default='extra.csv')
    args=p.parse_args()
    with Pool(args.jobs) as workers,open(args.out,'w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['seed','plays','lost','extra'])
        for row in workers.imap_unordered(run,[(s,n,args.policy,args.kickers) for s in range(args.seed,args.seed+args.runs) for n in (3,4)]):
            writer.writerow(row)
            f.flush()
