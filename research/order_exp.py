"""Knower-order experiment (offline only): v1.0.17 baseline (A) vs the same bot that also re-orders knowers (B).

  python research/order_exp.py --seeds 70000:70600 --jobs 30 --out research/results/order_v1017.csv

Bot = the released v1.0.17 decision code, loaded unchanged from research/v1017_src (extracted with
`git show v1.0.17:<file>`, commit in SOURCE_COMMIT; check with --verify-source):
  play / discard : planner.choose  (dict(st, enhanced=True); money read once per round, as pilot.hand)
  shop           : pilot.shop with ENHANCED: market.offers -> market.select_lagers -> market.affordable, one purchase
                   per pass, reroll when money >= market.REROLL_MIN and pass < market.REROLL_TURNS, never sells,
                   a bought knower is appended on the right (pilot never calls auto.reorder)
  growth         : as pilot.hand / pilot.run (双射之冠 +8 on PAIR, 饱和集 +4 on 5 scoring cards, 苦修 +.3 on a
                   victory with >= 3 discards left) - done by simulate.Run.round, same rules
The game (truth) is simulate.Run with the research advise.py; with offline_eval and no '_truth' it is identical to
the released advise.evaluate(enhanced=True) (int truncation, 同乐/镜中/孪生 bonuses) - checked by --verify-scoring.

B changes one thing: every time the bot leaves a shop, a stable partition moves knowers with a 愉悦 edition
(joy > 1), a current mult > 1, or named 亲与爱 / 顺与从 / 最后一战 to the right; everything else keeps its order.
Drags = minimal moves (n - longest kept subsequence), counted only when the order actually changes.
Same per-round deck / shop / ocr streams (evaluate_scenarios.Trial.stream) in A and B; no future information.
"""
import argparse, csv, importlib.util, json, os, random, subprocess, sys, time
from collections import Counter
from multiprocessing import Pool
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
SRC = os.path.join(HERE, 'v1017_src')
sys.path[:0] = [HERE, ROOT]
import simulate
import evaluate_scenarios as scen
from experiments import make_cfg, Track

MODS = ('score', 'advise', 'strategy', 'market', 'rollout', 'planner')
MOVE_NAMES = ('亲与爱', '顺与从', '最后一战')


def load_release():
    """Import the released modules under their own names, without disturbing the research modules."""
    saved = {m: sys.modules.get(m) for m in MODS}
    path0 = list(sys.path)
    rel = {}
    try:
        for m in MODS:
            spec = importlib.util.spec_from_file_location(m, os.path.join(SRC, m + '.py'))
            mod = importlib.util.module_from_spec(spec)
            sys.modules[m] = mod            # so `import advise` inside the next release module binds the release one
            spec.loader.exec_module(mod)
            rel[m] = mod
    finally:
        sys.path[:] = path0                 # release advise.py inserts its own folder into sys.path
        for m, v in saved.items():
            if v is None: sys.modules.pop(m, None)
            else: sys.modules[m] = v
    return rel


REL = load_release()


def movable(k):
    return k.get('joy', 1) > 1 or k.get('mult', 1) > 1 or k.get('name') in MOVE_NAMES


def min_drags(before, after):
    """Fewest single-card moves turning `before` into `after` = n - LIS of positions."""
    pos = {id(k): i for i, k in enumerate(before)}
    seq = [pos[id(k)] for k in after]
    tails = []
    import bisect
    for x in seq:
        i = bisect.bisect_left(tails, x)
        tails[i:i + 1] = [x]
    return len(seq) - len(tails)


class V1017(Track, scen.Trial):
    reorder = False

    def setup(self, stats):
        self.stats = stats; self.timeline = []; self.drags = 0; self.reorders = []
        self.acts = Counter(); self.events_log = []

    def decide(self, cards, st, need):
        if st.get('_money_round') != self.rnd:          # pilot.hand reads the balance once per round
            st['money'] = self.money; st['_money_round'] = self.rnd
        action, idx, best = REL['planner'].plan(cards, dict(st, enhanced=True), need, self.stats)
        self.acts[action] += 1
        self.timeline.append((self.rnd, action, sorted(cards[i - 1] for i in idx)))
        return action, idx, best

    def shop(self):
        self.rng = self.stream('shop')
        market = REL['market']; st = self.st
        shop = self.draw_shop(); self.rerolls = 0
        for turn in range(7):
            rows = market.offers(st, simulate.screen(shop))
            if getattr(self, 'lager_filter', True):    # pilot.shop: only with ENHANCED (v1.0.18 default: off)
                rows = market.select_lagers(st, rows)
            for w, n, x, y, rec in rows:
                slot = simulate.SLOTS.index((x, y)); cost = shop[slot]['price']
                if not market.affordable(w, cost, self.money, rec, True): continue
                self.money -= cost; shop[slot] = None
                if rec: st['knowers'].append(rec)
                else:
                    h, b, r = market.LAGER[n]; a, c = st['levels'].get(h, REL['advise'].BASE[h]); st['levels'][h] = [a + b, c + r]
                st['owned'].append(n)
                self.events_log.append((self.rnd, 'buy', n, cost)); self.timeline.append((self.rnd, 'buy', n))
                break
            else:
                if self.money >= market.REROLL_MIN and turn < market.REROLL_TURNS:
                    cost = self.cfg.reroll + self.cfg.reroll_step * self.rerolls
                    self.money -= cost; self.rerolls += 1; shop = self.draw_shop()
                    self.events_log.append((self.rnd, 'reroll', '', cost)); self.timeline.append((self.rnd, 'reroll'))
                    continue
                break
        if self.reorder:
            self.leave_shop()

    def leave_shop(self):
        ks = self.st['knowers']
        new = [k for k in ks if not movable(k)] + [k for k in ks if movable(k)]
        if [id(k) for k in new] == [id(k) for k in ks]:
            return
        before = list(ks); d = min_drags(before, new)
        snap = lambda seq: [json.dumps(k, sort_keys=True, ensure_ascii=False) for k in seq]
        assert sorted(snap(before)) == sorted(snap(new))      # same instances: 宿命 / editions / growth untouched
        ks[:] = new
        self.drags += d
        self.reorders.append((self.rnd, [k['name'] for k in before], [k['name'] for k in new], d))
        self.timeline.append((self.rnd, 'reorder', [k['name'] for k in new]))


def run(args):
    seed, preset, arm = args
    cfg = make_cfg(preset, 'structured')
    stats = Counter()
    t = type('T', (V1017,), {'reorder': arm == 'B'})(cfg, seed, 'baseline')
    t.trace = []; t.setup(stats)
    t0 = time.perf_counter()
    res = t.play()
    return dict(seed=seed, preset=preset, arm=arm, lost=res['lost_at'] or 0,
                plays=t.acts['play'], discards=t.acts['discard'], drags=t.drags, reorders=len(t.reorders),
                rerolls=sum(1 for e in t.events_log if e[1] == 'reroll'), money_end=t.money,
                knowers=' '.join(str(a) for a, _ in t.trace), money=' '.join(str(b) for _, b in t.trace),
                owned='|'.join(res['owned']), final_order='|'.join(k['name'] + ('×1.5' if k.get('joy', 1) > 1 else '')
                                                                   for k in t.st['knowers']),
                reorder_log=json.dumps(t.reorders, ensure_ascii=False),
                timeline=json.dumps(t.timeline, ensure_ascii=False),
                thrift_switches=stats['thrift_switches'], secs=round(time.perf_counter() - t0, 2))


def verify_source():
    bad = []
    for m in MODS:
        rel = subprocess.run(['git', 'show', f'v1.0.17:{m}.py'], cwd=ROOT, capture_output=True).stdout
        if open(os.path.join(SRC, m + '.py'), 'rb').read().replace(b'\r\n', b'\n') != rel.replace(b'\r\n', b'\n'):
            bad.append(m)
    print('v1017_src matches tag v1.0.17' if not bad else f'DIFFERS: {bad}')
    return not bad


def verify_scoring(n=20000):
    """Research advise (game truth, offline_eval) vs released advise (enhanced) on random hands and lineups."""
    import advise as research_advise, shop_model
    rng = random.Random(7)
    names = list(shop_model.StructuredShop().knowers)
    deck = [r + s for r in research_advise.RANKS for s in 'MRSF']
    bad = 0
    for i in range(n):
        ks = []
        for nm in rng.sample(names, rng.randint(0, 6)):
            k = dict(id={'穷途之冠': 'qiongtu', '同盟': 'alliance', '辐射': 'radiate', '苦修': 'kuxiu'}.get(nm, 'named'), name=nm)
            roll = rng.random()
            if roll < .1: k['joy'] = 1.5
            elif roll < .2: k['red'] = rng.choice([10, 8, 16, 24])
            elif roll < .3: k['blue'] = 50
            if nm == '苦修': k['mult'] = rng.choice([1, 1.3, 1.6])
            ks.append(k)
        st = dict(knowers=ks, levels={}, last_play=rng.random() < .3)
        cards = rng.sample(deck, rng.randint(1, 5)); d = rng.randint(0, 3)
        a = research_advise.evaluate(cards, dict(st, offline_eval=True), discards=d)
        b = REL['advise'].evaluate(cards, dict(st, enhanced=True), discards=d)
        if (a['分数'], a['牌型'], a['计分牌']) != (b['分数'], b['牌型'], b['计分牌']):
            bad += 1
    print(f'scoring check: {n - bad}/{n} identical')
    return bad == 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--seeds', default='70000:70600')
    ap.add_argument('--presets', nargs='+', default=['afu', 'rose'])
    ap.add_argument('--arms', nargs='+', default=['A', 'B'])
    ap.add_argument('--jobs', type=int, default=30)
    ap.add_argument('--out')
    ap.add_argument('--verify-source', action='store_true')
    ap.add_argument('--verify-scoring', action='store_true')
    a = ap.parse_args()
    if a.verify_source or a.verify_scoring:
        ok = (not a.verify_source or verify_source()) & (not a.verify_scoring or verify_scoring())
        sys.exit(0 if ok else 1)
    lo, hi = map(int, a.seeds.split(':'))
    tasks = [(s, p, arm) for s in range(lo, hi) for p in a.presets for arm in a.arms]
    print('tasks', len(tasks), flush=True)
    t0 = time.time()
    with Pool(a.jobs) as pool, open(a.out, 'w', newline='', encoding='utf-8-sig') as f:
        w = None
        for i, row in enumerate(pool.imap_unordered(run, tasks, chunksize=2)):
            if w is None:
                w = csv.DictWriter(f, list(row.keys())); w.writeheader()
            w.writerow(row)
            if i % 200 == 0:
                f.flush(); print(i, len(tasks), round(time.time() - t0), flush=True)
    print('done', len(tasks), round(time.time() - t0))


if __name__ == '__main__':
    main()
