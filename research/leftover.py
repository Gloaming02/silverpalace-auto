"""E: "remaining-hand value" play planner on top of the released v1.0.18 enhanced planner (offline research).

Problem found (尔阁 III, 2026-12-17 08:45:27, hand AM AS KS QF JM JR JF TR 7R 7F, 4 plays, 0 discards, need 2250):
released rollout.plan returns the greedy play without any search when plays > 3, or when plays == 3 and
score*3 >= .95*need, or plays == 2 and score*2 >= .85*need; planner.plan falls back to it when no discards are left.
So the first play of every 4-play round (红蔷薇, 尔阁) and many 2-3-play decisions never look at what the play
leaves in hand, or at which ranks are already gone (seen / discarded).

This planner keeps the released choice (reference) unless a paired Monte Carlo over the unseen cards shows another
action wins THIS ROUND clearly more often:
  - immediate pass: if the greedy play already reaches the target, the reference is returned untouched;
  - candidates: the reference, the released MC candidates (plays and discards), plus every distinct play whose
    score is at least FLOOR x the best score (deduplicated by the cards it leaves; up to K plays);
  - each candidate is rolled out on the same N shuffles of the unseen cards (current hand + every card already
    played or discarded this round are excluded; no future deck order is read), follow-ups use the released
    rollout policy (greedy play from representative combos, released discard heuristic), with in-round growth of
    双射之冠 / 饱和集 and the remaining plays / discards;
  - switch only when the best candidate beats the reference by >= MARGIN*N rounds won AND by Z standard errors of
    the paired difference; otherwise keep the reference (so the coin / growth tie-breaks of planner.py stay).
Nothing is specific to the 尔阁 case.
"""
import math, random
from functools import lru_cache

N, K, FLOOR, MARGIN, Z = 256, 10, .5, .02, 2.0


def plan(REL, cards, st, need, stats, ref, trace=None):
    adv, strat, mc = REL['advise'], REL['strategy'], REL['rollout']
    s = dict(st, enhanced=True)
    plays, disc = s['plays'], s['disc']
    base = strat.plan(cards, s, need)
    if base[0] == 'play' and base[2]['分数'] >= need:
        return ref                                   # already passes: never trade a sure pass for potential
    if plays == 1 and not disc:
        return ref                                   # last play: the highest score is the only thing that matters
    owned = strat.names(s)
    if '辐射' in owned:
        return ref                                   # outside the rollout model (released code excludes it too)
    pool = mc.unseen(cards, s)
    if len(pool) < 5 * (plays + disc - 1):
        return ref
    choices = adv.solve(cards, s, discards=disc)
    actions, keys = [], set()

    def add(a):
        key = (a[0], tuple(sorted(a[1])))
        if key not in keys:
            keys.add(key); actions.append(a)
    add(ref); add(base)
    for a in mc.candidates(cards, s, base, choices):
        add(a)
    if plays > 1:
        best = choices[0]['分数']; left_seen = set(); extra = 0
        for c in choices:
            if c['分数'] < FLOOR * best or extra >= K:
                break
            left = tuple(sorted(x for i, x in enumerate(cards, 1) if i not in c['位置']))
            if left in left_seen:
                continue
            left_seen.add(left); extra += 1
            add(('play', list(c['位置']), c))
    stats['lo_searches'] += 1
    if len(actions) < 2:
        return ref

    @lru_cache(None)
    def state(last, pairs, fives):
        ks = [dict(k) for k in s['knowers']]
        for k in ks:
            if k['name'] in ('双射之冠', '饱和集'):
                k['red'] = k.get('red', 0) + (8 * pairs if k['name'] == '双射之冠' else 4 * fives)
        return dict(s, knowers=ks, last_play=last)

    @lru_cache(16384)
    def score(combo, last, d, pairs, fives):
        b = adv.evaluate(combo, state(last, pairs, fives), discards=d)
        return b['分数'], tuple(b['计分牌']), mc.gain(b)

    def rollout(action, deck):                       # same follow-up policy as rollout.search
        kind, idx, b = action
        hand = tuple(cards); picked = tuple(cards[i - 1] for i in idx)
        p, d, rest = plays, disc, need
        pairs = fives = offset = 0
        points, boost = b['分数'], mc.gain(b)
        while True:
            if kind == 'play':
                rest -= points; p -= 1; pairs += boost[0]; fives += boost[1]
                if rest <= 0 or not p:
                    return int(rest <= 0)
            else:
                d -= 1
            end = offset + len(picked)
            hand = tuple(sorted([c for c in hand if c not in picked] + deck[offset:end], key=mc.order))
            offset = end
            (points, used, boost), combo = max(((score(x, p == 1, d, pairs, fives), x) for x in mc.proposals(hand, owned)),
                                               key=lambda t: t[0][0])
            if points >= rest:
                return 1
            if d and (p == 1 or points * p < rest * .85):
                kind = 'discard'
                _, suits = mc.groups(hand, '同盟' in owned)
                suit = max(suits.values(), key=len)
                keep = suit if len(suit) == 4 and len(used) < 4 else used
                picked = tuple(c for c in reversed(hand) if c not in keep)[:5]
            else:
                kind, picked = 'play', combo

    rng = random.Random('|'.join(cards) + f'/{need}/{disc}/{plays}/leftover')
    res = [[0] * len(actions) for _ in range(N)]
    for r in range(N):
        deck = rng.sample(pool, len(pool))
        for i, a in enumerate(actions):
            res[r][i] = rollout(a, deck)
    wins = [sum(row[i] for row in res) for i in range(len(actions))]
    top = max(range(len(actions)), key=lambda i: (wins[i], -i))
    if trace is not None:
        trace.extend((a[0], [cards[i - 1] for i in a[1]], w) for a, w in zip(actions, wins))
    if top == 0:
        return ref
    b_ = sum(1 for row in res if row[top] and not row[0]); c_ = sum(1 for row in res if row[0] and not row[top])
    if b_ - c_ >= MARGIN * N and b_ - c_ >= Z * math.sqrt(max(b_ + c_, 1)):
        stats['lo_switches'] += 1
        return actions[top]
    return ref


def explain(REL, cards, st, need):
    """Debug helper: win counts of every candidate (used for the 尔阁 regression case)."""
    from collections import Counter
    stats, trace = Counter(), []
    ref = REL['planner'].plan(cards, dict(st, enhanced=True), need, stats)
    out = plan(REL, cards, st, need, stats, ref, trace)
    return ref, out, trace
