"""Offline replay: the live adapter (run_release.shop_step / decide path) must reproduce the frozen offline arms.

For each seed, run release_eval's E_s (and B) on the simulator twice: once as in the 18000-game validation, once
with shop() and decide() routed through the live runner's functions (runtime v1.0.18 modules + research
valuation loaded by run_release). Timelines (every play / discard / buy / swap / reroll) and results must match.
  python replay_check.py --seeds 72000:72020
"""
import argparse, importlib, json, sys, time
from collections import Counter
import run_release as RR

NAMES = set(RR.RS['_all']) | {'order_exp', 'release_eval'}


def load_release_eval():
    saved = {n: sys.modules.pop(n) for n in list(sys.modules) if n in NAMES}
    sys.modules.update(RR.RS['_all'])
    path0 = list(sys.path); sys.path[:0] = [str(RR.RES), str(RR.REPO)]
    try:
        return importlib.import_module('release_eval')
    finally:
        for n in list(sys.modules):
            if n in NAMES: sys.modules.pop(n)
        sys.path[:] = path0; sys.modules.update(saved)


REV = load_release_eval()
for _n in ('value_policy', 'growth_exp'):      # release_eval.build imports these lazily (no name clash)
    sys.modules[_n] = RR.RS['_all'][_n]


def live_shop(self):
    """Same mutation as ValueTrial.shop, decision from RR.shop_step."""
    self.rng = self.stream('shop'); self._cache = {}
    st = self.st; shop = self.draw_shop(); rerolls = 0
    for _ in range(12):
        what, arg, _, _ = RR.shop_step(st, shop, self.money, self.rnd, rerolls)
        if what == 'act':
            sc, kind, slot, i, new_st, cost, gain = arg
            item = shop[slot]; sold = None
            if kind == 'swap':
                sold = st['knowers'][i]['name']; st['owned'].remove(sold)
            self.money -= cost
            st['knowers'], st['levels'] = new_st['knowers'], new_st['levels']
            st['owned'].append(item['name']); shop[slot] = None
            self.events_log.append((self.rnd, kind, item['name'], item['price'], sold, round(gain, 3)))
            continue
        if what == 'reroll':
            self.money -= arg; rerolls += 1; shop = self.draw_shop()
            self.events_log.append((self.rnd, 'reroll', '', arg, None, 0))
            continue
        return


def live_decide(self, cards, st, need):
    if st.get('_money_round') != self.rnd:
        st['money'] = self.money; st['_money_round'] = self.rnd
    RR.RUN['arm'] = self.arm_name
    action, idx, best = RR.decide(cards, st, need)
    self.acts[action] += 1
    self.timeline.append((self.rnd, action, sorted(cards[i - 1] for i in idx)))
    return action, idx, best


def play(arm, seed, live):
    cfg = REV.make_cfg('afu', 'structured'); stats = Counter()
    t = REV.build(arm, cfg, seed, stats)
    if live:
        t.arm_name = arm
        t.decide = live_decide.__get__(t)
        if arm == 'E_s':
            t._shop_inner = lambda: live_shop(t)       # GrowthExp.shop -> _shop_inner -> ValueTrial.shop
    res = t.play()
    return res['lost_at'] or 0, t.timeline


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--seeds', default='72000:72010')
    ap.add_argument('--arms', nargs='+', default=['E_s', 'B'])
    a = ap.parse_args()
    lo, hi = map(int, a.seeds.split(':'))
    RR.RUN['file'] = None
    bad = 0
    for arm in a.arms:
        for s in range(lo, hi):
            t0 = time.time()
            r1, tl1 = play(arm, s, False); r2, tl2 = play(arm, s, True)
            same = (r1 == r2 and tl1 == tl2)
            bad += not same
            print(arm, s, 'lost_at', r1, r2, 'steps', len(tl1), 'MATCH' if same else 'DIFF', round(time.time() - t0, 1), flush=True)
            if not same:
                for i, (x, y) in enumerate(zip(tl1, tl2)):
                    if x != y: print('  first diff at', i, x, y); break
    print('mismatches', bad)


if __name__ == '__main__':
    main()
