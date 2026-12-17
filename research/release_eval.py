"""Pre-release (v1.0.19 test build) offline evaluation. Offline only: no game, no release code changed.

  python research/release_eval.py --seeds 72000:72600 --presets afu rose erge --arms A B C_n D_n E_n ... --out ...

Bot code: the released decision modules of v1.0.18 (identical to v1.0.17 for advise/strategy/market/planner/
rollout/score; research/v1017_src, checked against both tags). Arms:
  A    v1.0.18 default ("classic"): strategy.plan (no 'enhanced' flag: round(), no offline-only bonuses in the bot's
       own estimates), pilot.shop without select_lagers, reroll at >= 23 coins in the first 3 passes, no selling.
  B    v1.0.18 opt-in "enhanced": planner.choose + select_lagers (same shop otherwise).
  BE   B + remaining-hand planner (no selling, released shop untouched: the no-sell candidate; added after tuning
       showed value purchases without selling lose to B).
  C_s / C_n  value purchases (research value_h6r25) + the released planner;  _s sells (swap) / _n never sells but
             may still reroll with a full lineup (reroll_full; the earlier no-sell run had that confound).
  D_*  C + always buy 双射之冠 / 饱和集 when affordable (growth_exp force).
  E_*  D + remaining-hand planner (research/leftover.py) on top of the released planner.
  F_*  E (or D) + dynamic growth rate in the value of purchases (value_policy growth='dynamic').
Presets: afu = 阿芙 III, rose = 红蔷薇 VIII, erge = 尔阁 III (4 plays, 3 discards, 10 cards, 4 slots, 5 coins: plays /
discards / hand from the 1 live run in Codex release014/auto.log, slots and coins from Codex factors_report; weak).
The game itself (truth) is simulate.Run with offline_eval rules = released advise with enhanced (verified identical).
Per game it records every decision (timeline), the wall time of every play/discard decision and every shop.
"""
import argparse, csv, json, os, sys, time
from collections import Counter
from multiprocessing import Pool
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, ROOT]
import experiments
from experiments import make_cfg, Track
from order_exp import REL, V1017
import leftover

experiments.PRESETS.setdefault('erge', dict(plays=4, disc=3, hand=10, slots=4, money=5))
VALUE = dict(horizon=6, weights=(1, .8, .6, .5, .4, .3), reserve=25)


class Decide:
    play_mode = 'enhanced'

    def setup(self, stats):
        self.stats = stats; self.timeline = []; self.acts = Counter(); self.dec_ms = []; self.shop_ms = []
        self.drags = 0; self.reorders = []
        if not hasattr(self, 'events_log'): self.events_log = []

    def decide(self, cards, st, need):
        t0 = time.perf_counter()
        if self.play_mode == 'classic':
            s = {k: v for k, v in st.items() if k not in ('offline_eval', 'enhanced')}
            action, idx, best = REL['strategy'].plan(cards, s, need)
        else:
            if st.get('_money_round') != self.rnd:
                st['money'] = self.money; st['_money_round'] = self.rnd
            ref = REL['planner'].plan(cards, dict(st, enhanced=True), need, self.stats)
            if self.play_mode == 'leftover':
                ref = leftover.plan(REL, cards, st, need, self.stats, ref)
            action, idx, best = ref
        self.dec_ms.append(round((time.perf_counter() - t0) * 1000))
        self.acts[action] += 1
        self.timeline.append((self.rnd, action, sorted(cards[i - 1] for i in idx)))
        return action, idx, best

    def shop(self):
        t0 = time.perf_counter()
        n0 = len(self.events_log)
        super().shop()
        for e in self.events_log[n0:]:
            self.timeline.append((self.rnd, e[1], e[2]) if e[1] != 'reroll' else (self.rnd, 'reroll'))
        self.shop_ms.append(round((time.perf_counter() - t0) * 1000))


class ReleaseShop(Decide, V1017):
    """A / B: the released pilot.shop (V1017.shop logs into timeline itself, so do not duplicate)."""
    def shop(self):
        t0 = time.perf_counter()
        V1017.shop(self)
        self.shop_ms.append(round((time.perf_counter() - t0) * 1000))


def build(arm, cfg, seed, stats):
    if arm in ('A', 'B', 'BE'):
        cls = type('T', (ReleaseShop,), {'play_mode': {'A': 'classic', 'B': 'enhanced', 'BE': 'leftover'}[arm],
                                           'lager_filter': arm != 'A', 'reorder': False})
        t = cls(cfg, seed, 'baseline')
    else:
        import value_policy, growth_exp
        kind, sell = arm.split('_')
        mix = (growth_exp.GrowthExp,) if kind in 'DEF' else ()
        cls = type('T', (Track, Decide) + mix + (value_policy.ValueTrial,),
                   {'play_mode': 'leftover' if kind in 'EF' else 'enhanced'})
        t = cls(cfg, seed, 'baseline')
        p = dict(VALUE, sell=(sell == 's'), reroll_full=(sell == 'n'))
        if kind == 'F':
            p['growth'] = 'dynamic'
        t.configure(**p)
        if mix:
            t.gx = growth_exp.parse('force=双射之冠,饱和集')
    t.trace = []
    t.setup(stats)
    return t


def run(args):
    seed, preset, arm = args
    cfg = make_cfg(preset, 'structured')
    stats = Counter()
    t = build(arm, cfg, seed, stats)
    t0 = time.perf_counter()
    res = t.play()
    ev = getattr(t, 'events_log', [])
    return dict(seed=seed, preset=preset, arm=arm, lost=res['lost_at'] or 0,
                plays=t.acts['play'], discards=t.acts['discard'],
                rerolls=sum(1 for e in ev if e[1] == 'reroll'), swaps=sum(1 for e in ev if e[1] == 'swap'),
                money_end=t.money, knowers=' '.join(str(a) for a, _ in t.trace), money=' '.join(str(b) for _, b in t.trace),
                owned='|'.join(res['owned']), final='|'.join(k['name'] for k in t.st['knowers']),
                lo_searches=stats['lo_searches'], lo_switches=stats['lo_switches'],
                thrift_switches=stats['thrift_switches'],
                dec_ms=json.dumps(t.dec_ms), shop_ms=json.dumps(t.shop_ms),
                timeline=json.dumps(t.timeline, ensure_ascii=False), secs=round(time.perf_counter() - t0, 2))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--seeds', required=True)
    ap.add_argument('--presets', nargs='+', default=['afu', 'rose', 'erge'])
    ap.add_argument('--arms', nargs='+', required=True)
    ap.add_argument('--jobs', type=int, default=30)
    ap.add_argument('--out', required=True)
    ap.add_argument('--skip', nargs='*', default=[])
    ap.add_argument('--set', nargs='*', default=[], help='leftover parameters, e.g. MARGIN=.03 Z=2')
    a = ap.parse_args()
    for kv in a.set:
        k, v = kv.split('='); setattr(leftover, k, type(getattr(leftover, k))(v))
    lo, hi = map(int, a.seeds.split(':'))
    tasks = [(s, p, arm) for s in range(lo, hi) for p in a.presets for arm in a.arms]
    done = {(int(r['seed']), r['preset'], r['arm']) for f in a.skip for r in csv.DictReader(open(f, encoding='utf-8-sig'))}
    tasks = [t for t in tasks if t not in done]
    print('tasks', len(tasks), 'leftover', dict(N=leftover.N, K=leftover.K, FLOOR=leftover.FLOOR,
                                                 MARGIN=leftover.MARGIN, Z=leftover.Z), flush=True)
    t0 = time.time()
    with Pool(a.jobs, initializer=_init, initargs=(a.set,)) as pool, \
            open(a.out, 'w', newline='', encoding='utf-8-sig') as f:
        w = None
        for i, row in enumerate(pool.imap_unordered(run, tasks, chunksize=1)):
            if w is None:
                w = csv.DictWriter(f, list(row.keys())); w.writeheader()
            w.writerow(row)
            if i % 200 == 0:
                f.flush(); print(i, len(tasks), round(time.time() - t0), flush=True)
    print('done', len(tasks), round(time.time() - t0))


def _init(sets):
    for kv in sets:
        k, v = kv.split('='); setattr(leftover, k, type(getattr(leftover, k))(v))


if __name__ == '__main__':
    main()
