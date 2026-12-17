"""Offline early-shop policy. Estimate shortfalls without seeing the future deck."""
from functools import lru_cache
import random

import advise
import evaluate_mc as mc
import market
import simulate


@lru_cache(maxsize=32)
def probes(hand_size, plays, discards, no_face):
    # Up to two extra cards with discards approximates hand improvement.
    # These are independent scoring opportunities, not simulated full rounds.
    deck = mc.unseen([], {'no_face': no_face})
    rng = random.Random("early-shop-v1")
    size = min(len(deck), hand_size + min(2, discards))
    return tuple(tuple(sorted(rng.sample(deck, size), key=mc.order))
                 for _ in range(24 * plays))


def coverage(st, hands, target):
    """Average fraction of the target reached, capping excess points per round."""
    owned = {k['name'] for k in st['knowers']}
    plays = st['max_plays']
    score = total = 0
    for i, hand in enumerate(hands, 1):
        state = dict(st, last_play=i % plays == 0)
        score += max(advise.evaluate(combo, state, discards=st['max_disc'])['分数']
                     for combo in mc.proposals(hand, owned))
        if i % plays == 0:
            total += min(score, target)
            score = 0
    return total / (target * (len(hands) // plays))


def choose(st, shop, money, rnd, targets, hand_size, weights):
    """Prefer immediate scoring gain over a second speculative permanent buy."""
    held = st['knowers']
    free = st['slots'] - len(held)
    if not 1 <= rnd <= 3 or rnd >= len(targets) or len(held) >= 2:
        return None
    # Keep room for the core build. An unknown card may occupy its slot forever.
    if free < 4 or any(k.get('early_extra') for k in held):
        return None
    rows = market.offers(st, simulate.screen(shop), weights=weights)
    target = max(targets[rnd:4])
    base = None
    best = None
    margin = 0
    for w, name, x, y, rec in rows:
        if not rec or name == '白银生长':
            continue
        i = simulate.SLOTS.index((x, y))
        cost = shop[i]['price']
        if not market.affordable(w, cost, money, rec):
            continue
        balance = money - cost
        if rnd < 3 and (balance < 5 or free < 5 or money >= 15):
            continue
        if balance < market.REROLL_MIN <= money:
            continue
        if base is None:
            hands = probes(hand_size, st['max_plays'], st['max_disc'], st.get('no_face',False))
            base = coverage(st, hands, target)
            if base >= .80:
                return None
        gain = coverage(dict(st, knowers=held + [rec]), hands, target) - base
        # Require more benefit for a tight budget, lost interest and locked slots.
        lost_interest = min(5, money // 5) - min(5, balance // 5)
        hurdle = .004 * cost + .008 * lost_interest
        if free <= 5:
            hurdle += .02
        if market.sale_status(shop[i]) is not True:
            hurdle += .01
        if balance < 5:
            hurdle += .02
        # No inexpensive core yet: a modest boost can avert the first spike.
        if not held and base < .55:
            hurdle *= .5
        if gain - hurdle > margin:
            margin = gain - hurdle
            best = i, dict(rec, early_extra=True)
    return best
