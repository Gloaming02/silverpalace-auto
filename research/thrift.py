"""'Save plays' planner (offline research). Every play left at the end of a round is +1 clue (money).

evaluate_mc.plan plays at once whenever score x plays_left roughly covers the target, so in easy rounds it
spends all plays (e.g. 阿芙 III live run, round 2: 散证 90 x3 vs target 225) although discards are free.
This planner compares the same candidate actions by Monte Carlo rollouts whose continuation policy is
"finish now if possible, otherwise discard while discards remain, otherwise play the best hand", and scores
    value = win + lam * plays_left_when_won + mu * growth_plays
where growth_plays counts plays that grow 双射之冠 / 饱和集 (more plays = more growth, so saving plays has a cost).
An action is only chosen over the highest-win action if its win rate is within `tol` of it.
Rollouts see only the unseen-card pool, never the simulator's future deck.
"""
import random
from functools import lru_cache

import advise
import strategy
import evaluate_mc as mc

LAM, MU, TOL = 0.04, 0.02, 0.015


def plan(cards, st, need, stats, lam=LAM, mu=MU, tol=TOL):
    plays, disc = st['plays'], st['disc']
    owned = strategy.names(st)
    # Money from a saved play is only worth something if shops remain: none after the final round,
    # little near the end. v2 (2026-12-16): 16/29 red-rose regressions of v1 were final-round losses.
    try:
        r, total = map(int, str(st.get('cur_round')).split('/'))
        left = total - r
    except ValueError:
        left = 8
    if left <= 0:
        lam, mu, tol = 0.0, 0.0, 0.0
    else:
        lam = lam * min(1.0, left / 6)
    base = strategy.plan(cards, st, need)
    kind, _, b = base
    if plays == 1 or not disc or (kind == 'play' and b['分数'] >= need):
        return mc.plan(cards, st, need, stats)
    if '苦修' in owned or '辐射' in owned:          # 苦修 pays for unused discards; 辐射 is outside the rollout model
        return mc.plan(cards, st, need, stats)
    choices = advise.solve(cards, st, discards=disc)
    actions = mc.candidates(cards, st, base, choices)
    if len(actions) < 2:
        return mc.plan(cards, st, need, stats)
    pool = mc.unseen(cards, st)
    if len(pool) < 5 * (plays + disc - 1):
        return mc.plan(cards, st, need, stats)
    grow = {'双射之冠', '饱和集'} & owned
    rng = random.Random('|'.join(cards) + f'/{need}/{disc}/{plays}/thrift')

    @lru_cache(None)
    def state(last, pairs, fives):
        ks = [dict(k) for k in st['knowers']]
        for k in ks:
            if k['name'] in ('双射之冠', '饱和集'):
                k['red'] = k.get('red', 0) + (8 * pairs if k['name'] == '双射之冠' else 4 * fives)
        return dict(st, knowers=ks, last_play=last)

    @lru_cache(16384)
    def score(combo, last, d, pairs, fives):
        r = advise.evaluate(combo, state(last, pairs, fives), discards=d)
        return r['分数'], tuple(r['计分牌']), mc.gain(r)

    def rollout(action, deck):
        kind, idx, b0 = action
        hand = tuple(cards); picked = tuple(cards[i - 1] for i in idx)
        p, d, left = plays, disc, need
        pairs = fives = offset = growth = 0
        points, boost = b0['分数'], mc.gain(b0)
        while True:
            if kind == 'play':
                left -= points; p -= 1
                pairs += boost[0]; fives += boost[1]
                growth += (boost[0] if '双射之冠' in grow else 0) + (boost[1] if '饱和集' in grow else 0)
                if left <= 0: return 1, p, growth
                if not p: return 0, 0, growth
            else:
                d -= 1
            end = offset + len(picked)
            hand = tuple(sorted([c for c in hand if c not in picked] + deck[offset:end], key=mc.order))
            offset = end
            points, used, boost = max((score(x, p == 1, d, pairs, fives) for x in mc.proposals(hand, owned)),
                                      key=lambda x: x[0])
            if points >= left or not d:
                kind, picked = 'play', used
            else:
                kind = 'discard'
                _, suits = mc.groups(hand, '同盟' in owned)
                suit = max(suits.values(), key=len)
                keep = suit if len(suit) == 4 and len(used) < 4 else used
                picked = tuple(c for c in reversed(hand) if c not in keep)[:5]

    n = 160
    wins = [0] * len(actions); value = [0.0] * len(actions)
    for _ in range(n):
        deck = rng.sample(pool, len(pool))
        for i, a in enumerate(actions):
            w, left, g = rollout(a, deck)
            wins[i] += w; value[i] += w * (1 + lam * left) + mu * g
    stats['thrift_searches'] += 1
    best_win = max(wins)
    ok = [i for i in range(len(actions)) if wins[i] >= best_win - tol * n]
    top = max(ok, key=value.__getitem__)
    # never trade the MC baseline's own win estimate away: base is actions[0]
    if wins[top] < wins[0] - tol * n:
        top = 0
    if not lam and not mu and wins[top] <= wins[0]:
        top = 0          # final round: only switch for a strictly higher win estimate
    if top != 0:
        stats['thrift_switches'] += 1
    return actions[top]
