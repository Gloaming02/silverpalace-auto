"""'Save plays' planner (offline research). Every play left at the end of a round is +1 clue (money).

evaluate_mc.plan plays at once whenever score x plays_left roughly covers the target, so in easy rounds it
spends all plays (e.g. 阿芙 III live run, round 2: 散证 90 x3 vs target 225) although discards are free.
This planner compares candidate actions by Monte Carlo rollouts whose continuation policy is
"finish now if possible, otherwise discard while discards remain, otherwise play the best hand", scoring
    value = win * (1 + coin_value * plays_left_when_won + mu * growth_plays)
Rollouts see only the unseen-card pool, never the simulator's future deck.

v3 (after the first Codex review): whole played combination refills; growth only when won; the action
evaluate_mc.plan would take is the protected reference; final round defers to evaluate_mc.plan; coin value
depends on balance / shops left (CAP_ZERO: 0 at >= 25).
v4 (after the second review): safety-margin variants (TOL_MODE) and a dual planner (plan_dual): run
evaluate_mc.plan and this planner; if they disagree, compare just those two actions on 1024 shared
rollouts, keep the higher win estimate, and use saved plays only to break a statistical tie.
Knobs (module level) so experiments can switch parts off: SAVE, GROW, DYNAMIC, CAP_ZERO, TOL_MODE.
"""
import math
import random
from functools import lru_cache

import advise
import strategy
import evaluate_mc as mc

LAM, MU, TOL = 0.04, 0.02, 0.015
SAVE, GROW, DYNAMIC = True, True, True
CAP_ZERO = False   # coin value 0 at/above the 25 interest cap (red rose sits above it)
TOL_MODE = 'mc'    # 'mc': within TOL of the MC reference | 'zero': never below the reference
                   # 'decay': TOL scaled by rounds left / 13 | 'max': within TOL of the best candidate
DUAL_N = 1024
GATE = 0.0         # danger gate: if the MC reference's estimated pass rate is below GATE, play the reference
                   # (regression trace 2026-12-16: in 50%/42% of regressions the MC planner survives the
                   # thrift planner's own losing round, vs 22%/36% the other way round)


def coin_value(money, left):
    """Win-probability units per extra coin. One coin is worth more just below an interest step and while
    shops remain; above the 25 interest cap a coin is only spending money. `money` None = unknown (live)."""
    if left <= 0:
        return 0.0
    v = LAM * min(1.0, left / 6)
    if not DYNAMIC or money is None:
        return v
    if money < 25:
        bonus = 0.5 if (money + 1) % 5 == 0 else 0.2          # next coin completes an interest step
        return v * (1 + bonus * min(left, 4) / 4)
    if CAP_ZERO:
        return 0.0
    return v * (0.7 if money < 40 else 0.4)


def rounds_left(st):
    try:
        r, total = map(int, str(st.get('cur_round')).split('/'))
        return total - r
    except ValueError:
        return 8


def key(a):
    return a[0], tuple(sorted(a[1]))


def simulate_actions(cards, st, need, actions, n, lam, mu, tag):
    """Shared-deck rollouts. Returns (wins, values) per action."""
    plays, disc = st['plays'], st['disc']
    owned = strategy.names(st)
    pool = mc.unseen(cards, st)
    grow = {'双射之冠', '饱和集'} & owned
    rng = random.Random('|'.join(cards) + f'/{need}/{disc}/{plays}/{tag}')

    @lru_cache(None)
    def state(last, pairs, fives):
        ks = [dict(k) for k in st['knowers']]
        for k in ks:
            if k['name'] in ('双射之冠', '饱和集'):
                k['red'] = k.get('red', 0) + (8 * pairs if k['name'] == '双射之冠' else 4 * fives)
        return dict(st, knowers=ks, last_play=last)

    @lru_cache(16384)
    def score(combo, last, d, pairs, fives):
        res = advise.evaluate(combo, state(last, pairs, fives), discards=d)
        return res['分数'], tuple(res['计分牌']), mc.gain(res)

    def rollout(action, deck):
        kind, idx, b0 = action
        hand = tuple(cards); picked = tuple(cards[i - 1] for i in idx)
        p, d, rest = plays, disc, need
        pairs = fives = offset = growth = 0
        points, boost = b0['分数'], mc.gain(b0)
        while True:
            if kind == 'play':
                rest -= points; p -= 1
                pairs += boost[0]; fives += boost[1]
                growth += (boost[0] if '双射之冠' in grow else 0) + (boost[1] if '饱和集' in grow else 0)
                if rest <= 0: return 1, p, growth
                if not p: return 0, 0, 0
            else:
                d -= 1
            end = offset + len(picked)
            hand = tuple(sorted([c for c in hand if c not in picked] + deck[offset:end], key=mc.order))
            offset = end
            (points, used, boost), combo = max(((score(x, p == 1, d, pairs, fives), x) for x in mc.proposals(hand, owned)),
                                               key=lambda t: t[0][0])
            if points >= rest or not d:
                kind, picked = 'play', tuple(combo)       # the whole played combination leaves the hand
            else:
                kind = 'discard'
                _, suits = mc.groups(hand, '同盟' in owned)
                suit = max(suits.values(), key=len)
                keep = suit if len(suit) == 4 and len(used) < 4 else used
                picked = tuple(c for c in reversed(hand) if c not in keep)[:5]

    wins = [0] * len(actions); value = [0.0] * len(actions)
    for _ in range(n):
        deck = rng.sample(pool, len(pool))
        for i, a in enumerate(actions):
            w, saved, g = rollout(a, deck)
            wins[i] += w; value[i] += w * (1 + lam * saved + mu * g)
    return wins, value


def plan(cards, st, need, stats, tol=TOL):
    plays, disc = st['plays'], st['disc']
    owned = strategy.names(st)
    left = rounds_left(st)
    reference = lambda: mc.plan(cards, st, need, stats)
    if left <= 0:
        return reference()                       # final round: no shop left, pure survival
    base = strategy.plan(cards, st, need)
    kind, _, b = base
    if plays == 1 or not disc or (kind == 'play' and b['分数'] >= need):
        return reference()
    if '苦修' in owned or '辐射' in owned:          # 苦修 pays for unused discards; 辐射 is outside the rollout model
        return reference()
    pool = mc.unseen(cards, st)
    if len(pool) < 5 * (plays + disc - 1):
        return reference()
    ref = reference()
    choices = advise.solve(cards, st, discards=disc)
    actions = [ref]; keys = {key(ref)}
    for a in mc.candidates(cards, st, base, choices):
        if key(a) not in keys:
            keys.add(key(a)); actions.append(a)
    if len(actions) < 2:
        return ref
    lam = coin_value(st.get('money'), left) if SAVE else 0.0
    mu = (MU * min(1.0, left / 6)) if GROW else 0.0
    n = 160
    wins, value = simulate_actions(cards, st, need, actions, n, lam, mu, 'thrift')
    stats['thrift_searches'] += 1
    if wins[0] < GATE * n:
        stats['thrift_gated'] += 1
        return ref
    if TOL_MODE == 'zero':
        floor = wins[0]
    elif TOL_MODE == 'decay':
        floor = wins[0] - tol * n * min(1.0, left / 13)
    elif TOL_MODE == 'max':
        floor = max(wins) - tol * n
    else:
        floor = wins[0] - tol * n
    ok = [i for i in range(len(actions)) if wins[i] >= floor]
    top = max(ok, key=value.__getitem__) if ok else 0
    if top != 0:
        stats['thrift_switches'] += 1
    return actions[top]


def plan_dual(cards, st, need, stats):
    """Run both planners; on disagreement compare only their two actions on DUAL_N shared rollouts.
    Survival first: take the clearly better win estimate; inside the noise band, prefer the thrift value."""
    ref = mc.plan(cards, st, need, stats)
    th = plan(cards, st, need, stats)
    if key(th) == key(ref):
        return ref
    stats['dual_disagree'] += 1
    # a play that already reaches the target scores win=1 on every rollout, so a certain finish is never lost
    left = rounds_left(st)
    lam = coin_value(st.get('money'), left) if SAVE else 0.0
    mu = (MU * min(1.0, left / 6)) if GROW else 0.0
    n = DUAL_N
    wins, value = simulate_actions(cards, st, need, [ref, th], n, lam, mu, 'dual')
    p0, p1 = wins[0] / n, wins[1] / n
    # paired difference: standard error from the binomial variance of both (conservative)
    se = math.sqrt(max(p0 * (1 - p0) + p1 * (1 - p1), 1e-9) / n)
    if p1 - p0 > 2 * se:
        choice = th
    elif p0 - p1 > 2 * se:
        choice = ref
    else:
        choice = th if value[1] > value[0] else ref
    if choice is th:
        stats['dual_thrift'] += 1
    return choice
