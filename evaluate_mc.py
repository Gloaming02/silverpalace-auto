"""Offline paired experiment. No access to the simulator's future deck."""
import argparse
from collections import Counter, defaultdict
import csv
from functools import lru_cache
from itertools import combinations
from multiprocessing import Pool
import random
import time

import advise
import simulate
import strategy
from evaluate_scenarios import Trial

REFILL_FIX = True
TARGETS = [150,225,300,1500,2250,3000,4000,6000,8000,10000,15000,20000,25000,37500]


def order(card):
    return -advise.RANKS.index(card[0]), card[1]


def unseen(cards, st):
    known = set(cards) | set(st.get('seen', []))
    return [r+s for r in advise.RANKS if not (st.get('no_face') and r in 'JQK')
            for s in 'MRSF' if r+s not in known]


def groups(hand, alliance):
    suits = defaultdict(list)
    ranks = defaultdict(list)
    for c in hand:
        ranks[c[0]].append(c)
        key = ('M' if c[1] in 'MR' else 'S') if alliance else c[1]
        suits[key].append(c)
    return ranks, suits


def proposals(hand, owned):
    # Cheap follow-up policy. Score representative hands with the real evaluator.
    ranks, suits = groups(hand, '同盟' in owned)
    yield hand[:1]
    yield hand[:5]
    pairs = []
    for group in ranks.values():
        if len(group) >= 2:
            pairs.append(group)
            yield tuple(group[:2])
            if len(group) > 2:
                yield tuple(group)
    for a,b in combinations(pairs,2):
        yield tuple(a[:2]+b[:2])
        if len(a)>=3:
            yield tuple(a[:3]+b[:2])
        if len(b)>=3:
            yield tuple(a[:2]+b[:3])
    for group in suits.values():
        if len(group)>=5:
            yield tuple(group[:5])
    high = [v[0] for v in ranks.values()]
    for start in range(len(high)-4):
        run = high[start:start+5]
        if advise.RANKS.index(run[0][0])-advise.RANKS.index(run[-1][0]) <= (8 if '跳跃' in owned else 4):
            yield tuple(run)


def gain(result):
    return int(result['牌型'] in strategy.PAIR), int(len(result['计分牌'])==5)


def candidates(cards, st, base, choices):
    actions = [base]
    keys = {(base[0], tuple(sorted(base[1])))}

    def add(kind, indices, result):
        key = kind, tuple(sorted(indices))
        if indices and key not in keys:
            keys.add(key)
            actions.append((kind, list(indices), result))

    best = choices[0]
    if st['plays'] > 1:
        add('play', best['位置'], best)
        alt = next((x for x in choices if x['计分牌'] != best['计分牌']
                    and x['分数'] >= .75*best['分数']), None)
        if alt:
            add('play', alt['位置'], alt)
    if st['disc']:
        def keep(group):
            add('discard', [i for i,c in reversed(list(enumerate(cards,1))) if c not in group][:5], best)
        keep(best['计分牌'])
        ranks, suits = groups(cards, '同盟' in strategy.names(st))
        keep([c for v in ranks.values() if len(v)>=2 for c in v])
        for suit in suits.values():
            if len(suit)>=3:
                keep(suit)
        keep([])
    return actions


def kicker_moves(cards, st, choices, base):
    """Score the proposed discard as a play and consider tied kicker sets."""
    # With two redraws left, spending a play for turnover is rarely urgent.
    if st['plays'] < 2 or st['disc'] > 1 or '辐射' in strategy.names(st):
        return []
    best = choices[0]
    if best['牌型'] not in strategy.PAIR or len(best['计分牌']) >= 5:
        return []
    result = []
    if base[0] == 'discard':
        drop = sorted(base[1])
        same = next((c for c in choices if c['位置'] == drop), None)
        if same and same['分数'] == best['分数'] and same['牌型'] == best['牌型']:
            result.append(same)

    # Compare equal scores separately by draw count. Keep duplicate ranks,
    # four-card runs and long suits rather than always shedding low cards.
    def potential(move):
        left = [c for i,c in enumerate(cards,1) if i not in move['位置']]
        ranks, suits = groups(left, '同盟' in owned)
        run = max(sum(r in ranks for r in advise.RANKS[i:i+5]) for i in range(9))
        suit = max(map(len,suits.values()),default=0)
        pairs = sum(len(group)-1 for group in ranks.values())
        return (int(run>=4)+int(suit>=4), pairs, max(run,suit), sum(map(advise.val,left)))

    owned = strategy.names(st)
    by_size = defaultdict(list)
    for c in choices:
        if c['分数'] < best['分数']:
            break
        if c['牌型'] == best['牌型'] and len(c['位置']) > len(c['计分牌']):
            by_size[len(c['位置'])].append(c)
    for group in by_size.values():
        result.append(max(group,key=potential))
    return result


def search(cards, st, need, base, actions, stats):
    owned = strategy.names(st)
    pool = unseen(cards, st)
    rng = random.Random('|'.join(cards)+f"/{need}/{st['disc']}/{st['plays']}")
    if len(pool) < 5*(st['plays']+st['disc']-1):
        return base

    @lru_cache(None)
    def state(last, pairs, fives):
        ks = [dict(k) for k in st['knowers']]
        for k in ks:
            if k['name'] in ('双射之冠','饱和集'):
                k['red'] = k.get('red',0)+(8*pairs if k['name']=='双射之冠' else 4*fives)
        return dict(st, knowers=ks, last_play=last)

    @lru_cache(16384)
    def score(combo, last, disc, pairs, fives):
        b = advise.evaluate(combo, state(last,pairs,fives), discards=disc)
        return b['分数'], tuple(b['计分牌']), gain(b)

    def rollout(action, deck):
        kind, idx, b = action
        hand = tuple(cards)
        picked = tuple(cards[i-1] for i in idx)
        plays, disc, left = st['plays'], st['disc'], need
        pairs = fives = offset = 0
        points, boost = b['分数'], gain(b)
        while True:
            if kind == 'play':
                left -= points
                plays -= 1
                pairs += boost[0]
                fives += boost[1]
                if left <= 0 or not plays:
                    return int(left <= 0)
            else:
                disc -= 1
            end = offset+len(picked)
            hand = tuple(sorted([c for c in hand if c not in picked]+deck[offset:end], key=order))
            offset = end
            (points, used, boost), combo = max(((score(x,plays==1,disc,pairs,fives), x)
                                       for x in proposals(hand,owned)), key=lambda t:t[0][0])
            if points >= left:
                return 1
            if disc and (plays==1 or points*plays < left*.85):
                kind = 'discard'
                _, suits = groups(hand,'同盟' in owned)
                suit = max(suits.values(),key=len)
                keep = suit if len(suit)==4 and len(used)<4 else used
                picked = tuple(c for c in reversed(hand) if c not in keep)[:5]
            else:
                # REFILL_FIX: the whole played combination leaves the hand (a 5-card 散证 refills 5),
                # not only its scoring cards. Off = the original behaviour, kept for ablation.
                kind, picked = 'play', (tuple(combo) if REFILL_FIX else used)

    wins = [0]*len(actions)
    n = 0
    for limit in (64,128,256):
        while n < limit:
            deck = rng.sample(pool, len(pool))
            for i,a in enumerate(actions):
                wins[i] += rollout(a,deck)
            n += 1
        top = max(range(len(actions)), key=wins.__getitem__)
        gap = wins[top]-wins[0]
        if not gap or gap >= .20*n or gap < .04*n:
            break
    stats['searches'] += 1
    stats['samples'] += n
    if gap >= .10*n:
        stats['switches'] += 1
        return actions[top]
    return base


def preserves_flush_draw(cards, st, base):
    # The fallback policy values pairs highly and can spend the last
    # discard breaking a four-card flush draw the original policy kept.
    if st['disc'] != 1 or base[0] != 'discard':
        return False
    kept = [c for i,c in enumerate(cards,1) if i not in base[1]]
    _, suits = groups(kept,'同盟' in strategy.names(st))
    return any(len(group)>=4 for group in suits.values())


def plan(cards, st, need, stats, *, kickers=False):
    base = strategy.plan(cards,st,need)
    kind, _, b = base
    plays, disc = st['plays'], st['disc']
    if (kind=='play' and b['分数']>=need) or (plays==1 and not disc):
        return base
    # Representative follow-ups omit kicker variants. Their scores are
    # unreliable when every card counts. Protect strong penultimate plays.
    if '辐射' in strategy.names(st) or preserves_flush_draw(cards,st,base):
        return base
    if plays==2 and kind=='play' and b['分数']*plays >= need*.85:
        return base
    if plays>3 or (plays>1 and b['分数']*plays >= need*(.95 if plays==3 else 1.2)):
        return base
    choices = advise.solve(cards,st,discards=disc)
    if plays==2 and strategy.two_play_finish(choices,st,need,b):
        return base
    actions = candidates(cards,st,base,choices)
    if kickers:
        keys = {(kind,tuple(sorted(idx))) for kind,idx,_ in actions}
        for move in kicker_moves(cards,st,choices,base):
            key = 'play',tuple(move['位置'])
            if key not in keys:
                actions.append(('play',move['位置'],move))
                keys.add(key)
    if len(actions)<2:
        return base
    return search(cards,st,need,base,actions,stats)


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
