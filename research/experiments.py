"""Paired offline experiments: shop model x purchase policy x preset. No game access, no future information.

  python research/experiments.py --seeds 10000:10600 --presets afu rose --shops old structured \
      --policies late --jobs 28 --out research/results/base.csv

Every (seed, preset) uses the same per-round deck stream in every arm (evaluate_scenarios.Trial.stream), so deck
order is paired; shops come from a per-round 'shop' stream and differ when the shop model differs.
Columns: lost (0 = cleared), knowers at the start of each round, money at the start of each round, spending.
"""
import argparse, csv, json, os, sys, time
from collections import Counter
from multiprocessing import Pool
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, ROOT]
import simulate, shop_model
import evaluate_mc as mc
import evaluate_lineup as lineup
import evaluate_scenarios as scen

PRESETS = {
    # plays, discards, hand, knower slots, starting money (OFFLINE_EVAL.md presets; income 3 + plays left + interest)
    'afu': dict(plays=3, disc=3, hand=8, slots=6, money=5),
    'rose': dict(plays=4, disc=3, hand=8, slots=5, money=15),
}


def shop_variant(name):
    """(shop_model or None, reroll_step). 'old' is the original simulator."""
    S = shop_model.StructuredShop
    table = {
        'old': (None, 0),
        'structured': (S(), 1),
        # sensitivity arms: one assumption changed at a time
        's_ed_old': (S(editions={'恐惧': .2, '狡猾': .2, '愉悦': .1}), 1),   # old 50% edition rate, now priced
        's_ed0': (S(editions={}), 1),
        's_ed15': (S(editions={'恐惧': .05, '狡猾': .05, '愉悦': .05}), 1),
        's_uniform': (S(weights='uniform'), 1),
        's_rarity': (S(weights='rarity'), 1),
        's_owned': (S(exclude_owned=False), 1),
        's_k60': (S(top={'k': .60, 'l': .21, 's': .19}), 1),
        's_k71': (S(top={'k': .71, 'l': .155, 's': .135}), 1),
        's_flat_reroll': (S(), 0),
    }
    if name in table:
        return table[name]
    # 2026-12-17 sensitivity: core-card appearance x0.7 / x1.3, edition rate 15% / 32% (same 恐惧:狡猾:愉悦 split)
    sh = S()
    if name.startswith('s_core'):
        f = int(name[6:]) / 100
        for n in ('双射之冠', '饱和集'):
            sh.kw[n] *= f
    elif name.startswith('r_'):
        # "what if we misread a card": only the simulated game uses these rules, the bot keeps its own
        sh.truth = {'r_sat2': {'sat_step': 2}, 'r_sat0': {'sat_step': 0}, 'r_ss2': {'ss_types': ('成对', '双发')},
                    'r_nobonus': {'no_bonus': True}}[name]
    elif name.startswith('s_edp'):
        f = int(name[5:]) / 100 / sum(sh.editions.values())
        sh.editions = {k: v * f for k, v in sh.editions.items()}
    else:
        raise KeyError(name)
    return sh, 1


def make_cfg(preset, shop):
    cfg = simulate.parser().parse_args([])
    p = PRESETS[preset]
    cfg.targets = mc.TARGETS
    cfg.plays, cfg.disc, cfg.hand, cfg.slots, cfg.money = p['plays'], p['disc'], p['hand'], p['slots'], p['money']
    cfg.income, cfg.reroll, cfg.per_play = 3, 4, 1
    cfg.shop_model, cfg.reroll_step = shop_variant(shop)
    return cfg


class Track:
    """Mixin: record knowers/money at each round start and spending."""
    def round(self, rnd, total, opp):
        self.trace.append((len(self.st['knowers']), self.money))
        first = self.__dict__.setdefault('grow_first', {})
        for k in self.st['knowers']:      # first round each growth knower is held at round start
            n = k['name'].replace('·off', '')
            if n in ('双射之冠', '饱和集', '苦修') and n not in first:
                first[n] = rnd
        return super().round(rnd, total, opp)


class LagerFilter:
    """Mixin for the rule-based (pilot.shop) arms: restrict which lagers the market rules may buy.
    lag2  = only lagers whose hand type is among the 2 most played types this run (played >= 2 times)
    nolag = never buy lagers
    lagsel = lag2, but 成对/双发 also allowed until two main types are established"""
    lager_mode = None
    def shop_rows(self, shop):
        rows = super().shop_rows(shop)
        if not self.lager_mode: return rows
        import market
        played = self.st.get('played', {})
        top = [h for h, n in sorted(played.items(), key=lambda kv: -kv[1])[:2] if n >= 2]
        out = []
        for r in rows:
            if r[1] in market.LAGER:
                if self.lager_mode == 'nolag': continue
                if self.lager_mode == 'lagsel':
                    # selective: main types = 2 most played (>=2 plays); until two are established,
                    # also the common early types 成对/双发 so the early game is not left without upgrades
                    main = set(top) if len(top) >= 2 else set(top) | {'成对', '双发'}
                    if market.LAGER[r[1]][0] not in main: continue
                if self.lager_mode == 'lag2' and market.LAGER[r[1]][0] not in top: continue
            out.append(r)
        return out


class LiveFull:
    """Mixin: the exact purchase rules of the live collector (Codex live_full = live_premium + early extra):
    production market rows; while fewer than 3 knowers, also edition (blue/red) knowers from the resale weights
    at w=10; in rounds 1-3 with fewer than 2 knowers, one extra row chosen by shop_policy.choose."""
    def shop_rows(self, shop):
        import market, evaluate_resale as er, evaluate_extra, shop_policy
        st = self.st; ls = simulate.screen(shop)
        rows = market.offers(st, ls)
        if len(st['knowers']) < 3:
            known = {r[1] for r in rows}
            for w, n, x, y, rec in market.offers(st, ls, weights=er.WEIGHTS):
                if n in known or not rec or not ('blue' in rec or 'red' in rec): continue
                rows.append((10, n, x, y, rec))
            rows = sorted(rows, key=lambda r: -r[0])
        rnd = self.rnd
        if len(st['knowers']) >= 2 or not 1 <= rnd <= 3: return rows
        ext = market.offers(st, ls, weights=evaluate_extra.EXTRA)
        if not ext: return rows
        offer = [None] * 4
        for w, n, x, y, rec in ext:
            if rec and n not in {q[1] for q in rows}:
                i = simulate.SLOTS.index((x, y))
                offer[i] = dict(name=n, price=shop[i]['price'], desc=shop[i].get('desc', ''))
        if not any(offer): return rows
        res = shop_policy.choose(dict(st, offline_eval=True), offer, self.money, rnd, mc.TARGETS,
                                 8 + int('特权' in st.get('owned', [])), evaluate_extra.EXTRA)
        if res:
            i, rec = res
            rows.append((evaluate_extra.EXTRA[rec['name']], rec['name'], *simulate.SLOTS[i], rec))
        return rows


def make_decide(planner, t, stats):
    """Play planner by name ('' = evaluate_mc.plan with the refill fix)."""
    if planner.startswith('thrift') or planner.startswith('dual') or planner.startswith('mcold'):
        import thrift
        # name = base[_suffix...]; base: thrift | dual | mcold (original MC without the refill fix)
        # knobs: none (no reward), save, grow, static (fixed coin value), cap (coin 0 at >=25),
        #        tolzero / toldecay / tolmax (safety margin), ed15/... handled by the shop variant, not here
        parts = planner.split('_')
        base_name, opts = parts[0], set(parts[1:])
        save = not ({'none', 'grow'} & opts); grow = not ({'none', 'save'} & opts)
        dynamic = 'static' not in opts; cap = 'cap' in opts
        gate = next((int(o[4:]) / 100 for o in opts if o.startswith('gate')), 0.0)   # e.g. thrift_cap_gate90
        tol_mode = 'zero' if 'tolzero' in opts else 'decay' if 'toldecay' in opts else 'max' if 'tolmax' in opts else 'mc'
        def decide(cards, st, need, t=t):
            thrift.SAVE, thrift.GROW, thrift.DYNAMIC, thrift.CAP_ZERO, thrift.TOL_MODE = save, grow, dynamic, cap, tol_mode
            thrift.GATE = gate
            mc.REFILL_FIX = 'oldrefill' not in opts and base_name != 'mcold'
            st['money'] = t.money           # balance known to the planner (the live wrapper can read it too)
            if base_name == 'mcold':
                return mc.plan(cards, st, need, stats)
            if base_name == 'dual':
                return thrift.plan_dual(cards, st, need, stats)
            return thrift.plan(cards, st, need, stats)
        return decide
    def decide(cards, st, need):
        mc.REFILL_FIX = True
        return mc.plan(cards, st, need, stats)
    return decide


def build(policy, cfg, seed, stats):
    policy, _, gspec = policy.partition('#')     # growth_exp options, e.g. '#inj=双射之冠@2'
    policy, _, planner = policy.partition('+')   # e.g. 'late+thrift': same purchases, 'save plays' play planner
    policy, _, lmode = policy.partition('@')     # e.g. 'prod@lag2': production rules, fewer lagers
    if policy == 'livefull':
        cls = type('T', (Track, LagerFilter, LiveFull, scen.Trial), {'lager_mode': lmode or None})
        t = cls(cfg, seed, 'baseline')
    elif lmode:
        cls = type('T', (Track, LagerFilter, scen.Trial), {'lager_mode': lmode})
        t = cls(cfg, seed, 'baseline')
    elif policy == 'late':  # previous best offline baseline: budget early buys + last-shop top-up, no selling
        cls = type('T', (Track, lineup.Trial), {})
        t = cls(cfg, seed, 'baseline')
        t.policy, t.rate, t.sell, t.possible = 'budget', 0, False, False
        t.extra, t.buys, t.trades, t.counts, t.topups = [], [], [], [], []
        t.finish, t.policy_mode = (None, None), 'late'
    elif policy == 'prod':  # production market rules only (pilot.shop), same MC play
        cls = type('T', (Track, scen.Trial), {})
        t = cls(cfg, seed, 'baseline')
    else:
        import value_policy, growth_exp
        mix = (growth_exp.GrowthExp,) if gspec else ()
        cls = type('T', (Track,) + mix + (value_policy.ValueTrial,), {})
        t = cls(cfg, seed, 'baseline')
        t.configure(**value_policy.POLICIES[policy])
        if gspec:
            t.gx = growth_exp.parse(gspec)
    t.trace = []
    t.decide = make_decide(planner, t, stats)
    return t


def run(args):
    seed, preset, shop, policy = args
    cfg = make_cfg(preset, shop)
    stats = Counter()
    t = build(policy, cfg, seed, stats)
    spent = Counter()
    real_shop = t.shop
    start = time.perf_counter()
    res = t.play()
    k = [a for a, _ in t.trace]; m = [b for _, b in t.trace]
    return dict(seed=seed, preset=preset, shop=shop, policy=policy, lost=res['lost_at'] or 0,
                knowers_end=res['knowers'], money_end=t.money,
                knowers=' '.join(map(str, k)), money=' '.join(map(str, m)),
                owned='|'.join(res['owned']), grow_first=json.dumps(getattr(t, 'grow_first', {}), ensure_ascii=False), core_seen=json.dumps(getattr(t, 'screen_log', []), ensure_ascii=False),
                screens=json.dumps(getattr(t, 'screens_seen', {})),
                events=json.dumps(getattr(t, 'events_log', []), ensure_ascii=False),
                secs=round(time.perf_counter() - start, 2))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--seeds', default='10000:10600')
    ap.add_argument('--presets', nargs='+', default=['afu', 'rose'])
    ap.add_argument('--shops', nargs='+', default=['old', 'structured'])
    ap.add_argument('--policies', nargs='+', default=['late'])
    ap.add_argument('--jobs', type=int, default=28)
    ap.add_argument('--out', required=True)
    ap.add_argument('--skip', nargs='*', default=[], help='CSV files whose (seed, preset, shop, policy) rows are done')
    a = ap.parse_args()
    lo, hi = map(int, a.seeds.split(':'))
    tasks = [(s, p, sh, po) for s in range(lo, hi) for p in a.presets for sh in a.shops for po in a.policies]
    done = {(int(r['seed']), r['preset'], r['shop'], r['policy'])
            for f in a.skip for r in csv.DictReader(open(f, encoding='utf-8-sig'))}
    tasks = [t for t in tasks if t not in done]
    print('tasks', len(tasks), 'skipped', len(done), flush=True)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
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
