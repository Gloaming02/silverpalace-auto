"""Per-game regression analysis with counterfactual replays (offline; no future-deck access by any planner).

For every seed where arm A wins and arm B loses:
  1. replay both games, recording every play decision (round, hand, need, plays, discards, action) and every shop
     visit (money and owned list before/after);
  2. find the first divergence: a play decision with identical inputs but a different action ('play'), a shop visit
     with identical inputs but a different outcome ('shop'), or inputs that already differ ('state');
  3. at a play divergence, estimate win rates of A's action, B's action and every other candidate on 1024 shared
     rollouts of the unseen-card pool (pure survival, no money/growth reward) -> is there a better third action?
  4. counterfactuals on B (deterministic: per-round deck streams are fixed by the seed):
       flip1   - only the divergent decision taken by A's planner
       round   - every decision of that round taken by A's planner
       rest    - every play decision from there on taken by A's planner (B's shop policy kept)
     A counterfactual that turns B's loss into a win localises the cause.
Usage:
  python research/regress_trace.py --csv research/results/final_fresh.csv --preset afu \
      --a value_h6r25 --b value_h6r25+thrift_cap --out research/results/regress_afu.csv [--jobs 28] [--limit N]
The arm names in --a/--b are run with the CURRENT code (planners named as in experiments.make_decide).
"""
import argparse, copy, csv, os, sys
from collections import Counter
from multiprocessing import Pool
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, ROOT]
import experiments as ex
import evaluate_mc as mc
import advise, strategy, thrift


def play(preset, seed, arm, override=None):
    """override: (planner_name, predicate(dec_index, round) -> bool). Returns (lost, decisions, shops)."""
    cfg = ex.make_cfg(preset, 'structured')
    stats = Counter()
    t = ex.build(arm, cfg, seed, stats)
    own = t.decide
    other = ex.make_decide(override[0], t, Counter()) if override else None
    decs, shops = [], []

    def decide(cards, st, need):
        i = len(decs); rnd = getattr(t, 'rnd', None)
        use_other = override is not None and override[1](i, rnd)
        inp = (rnd, tuple(cards), need, st['plays'], st['disc'], len(st['knowers']))
        a = (other or own)(cards, st, need) if use_other else own(cards, st, need)
        decs.append(dict(i=i, inp=inp, act=(a[0], tuple(sorted(a[1]))), money=t.money,
                         knowers=tuple(k['name'] for k in st['knowers'])))
        return a
    t.decide = decide
    real_shop = t.shop

    def shop():
        before = (t.rnd, t.money, tuple(t.st['owned']))
        real_shop()
        shops.append(dict(inp=before, out=(t.money, tuple(t.st['owned']))))
    t.shop = shop
    res = t.play()
    return res['lost_at'] or 0, decs, shops


def first_divergence(da, sa, db, sb):
    """Walk both games in time order (shops happen between rounds)."""
    ia = ib = 0
    for k in range(min(len(da), len(db))):
        a, b = da[k], db[k]
        if a['inp'] != b['inp']:
            # inputs differ: find the latest shop before this round whose outcome differed
            rnd = b['inp'][0]
            shop_diff = None
            for x, y in zip(sa, sb):
                if x['inp'][0] >= rnd: break
                if x != y:
                    shop_diff = ('shop' if x['inp'] == y['inp'] else 'state_shop', x['inp'][0]); break
            return dict(kind=shop_diff[0] if shop_diff else 'state', index=k, round=b['inp'][0],
                        shop_round=shop_diff[1] if shop_diff else None)
        if a['act'] != b['act']:
            return dict(kind='play', index=k, round=a['inp'][0])
    return dict(kind='none', index=None, round=None)


def estimate(preset, seed, arm_b, k, act_a, act_b):
    """Win estimates at B's decision k for A's action, B's action and all other candidates (1024 rollouts)."""
    cfg = ex.make_cfg(preset, 'structured'); t = ex.build(arm_b, cfg, seed, Counter())
    own = t.decide; box = {}

    class Stop(Exception): pass

    def decide(cards, st, need):
        if len(box.setdefault('n', [])) == k:
            box['ctx'] = (list(cards), copy.deepcopy(st), need)
            raise Stop
        box['n'].append(1)
        return own(cards, st, need)
    t.decide = decide
    try:
        t.play()
    except Stop:
        pass
    if 'ctx' not in box:
        return None
    cards, st, need = box['ctx']
    base = strategy.plan(cards, st, need)
    choices = advise.solve(cards, st, discards=st['disc'])
    acts, keys = [], set()
    for a in [x for x in mc.candidates(cards, st, base, choices)]:
        if thrift.key(a) not in keys: keys.add(thrift.key(a)); acts.append(a)
    def find(act):
        for a in acts:
            if thrift.key(a) == act: return a
        kind, idx = act
        r = advise.evaluate(tuple(cards[i - 1] for i in idx), dict(st, last_play=st['plays'] == 1), discards=st['disc'])
        a = (kind, list(idx), r); acts.append(a); keys.add(act); return a
    ia, ib = find(act_a), find(act_b)
    n = 1024
    wins, _ = thrift.simulate_actions(cards, st, need, acts, n, 0.0, 0.0, f'regress{seed}')
    best = max(range(len(acts)), key=wins.__getitem__)
    return dict(hand=' '.join(cards), need=need, plays=st['plays'], disc=st['disc'],
                p_a=round(wins[acts.index(ia)] / n, 3), p_b=round(wins[acts.index(ib)] / n, 3),
                p_best=round(wins[best] / n, 3), best=f'{acts[best][0]} {sorted(acts[best][1])}',
                third_better=int(thrift.key(acts[best]) not in (act_a, act_b) and wins[best] / n > max(wins[acts.index(ia)], wins[acts.index(ib)]) / n + .03))


def planner_of(arm):
    return arm.partition('+')[2]


def analyse(args):
    """First divergence + a localisation that is robust to butterfly effects: the latest round r* from which
    handing all play decisions to A's planner (B's shop policy kept) rescues B. If even r* = B's losing round
    works, A's planner survives B's own final state; otherwise B's earlier play cost it (money / growth /
    purchases) and the round r* says when."""
    preset, seed, arm_a, arm_b = args
    la, da, sa = play(preset, seed, arm_a)
    lb, db, sb = play(preset, seed, arm_b)
    row = dict(preset=preset, seed=seed, a=arm_a, b=arm_b, lost_a=la, lost_b=lb)
    same_purchase = arm_a.partition('+')[0] == arm_b.partition('+')[0]
    row['shops_identical'] = int(all(x == y for x, y in zip(sa, sb)))
    div = first_divergence(da, sa, db, sb)
    row.update(div_kind=div['kind'], div_index=div['index'], div_round=div['round'], div_shop_round=div.get('shop_round'))
    pa = planner_of(arm_a)
    if div['kind'] == 'play':
        k = div['index']
        act_a, act_b = da[k]['act'], db[k]['act']
        row.update(act_a=f'{act_a[0]} {list(act_a[1])}', act_b=f'{act_b[0]} {list(act_b[1])}')
        est = estimate(preset, seed, arm_b, k, act_a, act_b)
        if est: row.update(est)
        row['cf_flip1'] = play(preset, seed, arm_b, (pa, lambda i, rnd, k=k: i == k))[0]
    if not same_purchase or not lb:
        return row
    row['cf_lost_round'] = play(preset, seed, arm_b, (pa, lambda i, rnd, r=lb: rnd == r))[0]
    crit = None
    for r in range(lb, 0, -1):
        if play(preset, seed, arm_b, (pa, lambda i, rnd, r=r: (rnd or 0) >= r))[0] == 0:
            crit = r; break
    row['critical_round'] = crit
    if crit:
        # B's state entering the critical round vs A's (money, knowers)
        fb = next((d for d in db if d['inp'][0] == crit), None)
        fa = next((d for d in da if d['inp'][0] == crit), None)
        if fb: row.update(b_money_at_crit=fb['money'], b_knowers_at_crit=len(fb['knowers']))
        if fa: row.update(a_money_at_crit=fa['money'], a_knowers_at_crit=len(fa['knowers']))
        row['crit_is_lost_round'] = int(crit == lb)
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', required=True); ap.add_argument('--preset', required=True)
    ap.add_argument('--a', required=True); ap.add_argument('--b', required=True)
    ap.add_argument('--out', required=True); ap.add_argument('--jobs', type=int, default=28)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--a-run', help='arm name to replay A with current code (e.g. value_h6r25+mcold reproduces the '
                                    'pre-fix MC); default = --a')
    ap.add_argument('--b-run', help='same for B (e.g. value_h6r25+thrift_cap_oldrefill)')
    a = ap.parse_args()
    rows = list(csv.DictReader(open(a.csv, encoding='utf-8-sig')))
    res = {(r['policy'], r['seed']): r['lost'] for r in rows if r['preset'] == a.preset}
    seeds = sorted({int(s) for (p, s) in res if p == a.a and res[(p, s)] == '0' and res.get((a.b, s), '0') != '0'})
    if a.limit: seeds = seeds[:a.limit]
    print('regressed seeds', len(seeds), flush=True)
    with Pool(a.jobs) as pool:
        out = pool.map(analyse, [(a.preset, s, a.a_run or a.a, a.b_run or a.b) for s in seeds], chunksize=1)
    keys = []
    for r in out:
        for k in r:
            if k not in keys: keys.append(k)
    with open(a.out, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, keys); w.writeheader(); w.writerows(out)
    # summary
    print('reproduced (A wins, B loses):', sum(1 for r in out if r['lost_a'] == 0 and r['lost_b'] != 0), '/', len(out))
    print('divergence kinds', Counter(r['div_kind'] for r in out))
    pl = [r for r in out if r['div_kind'] == 'play']
    cr = [r for r in out if r.get('critical_round') not in (None, '')]
    print('localised by suffix replay', len(cr), '/', len(out),
          '| A planner survives B\'s own losing round', sum(r.get('cf_lost_round') == 0 for r in out),
          '| critical round = losing round', sum(r.get('crit_is_lost_round') == 1 for r in cr),
          '| critical round histogram', sorted(Counter(r['critical_round'] for r in cr).items()))
    if pl:
        print('play divergences', len(pl), 'flip1 fixes', sum(r.get('cf_flip1') == 0 for r in pl),
              'round fixes', sum(r.get('cf_round') == 0 for r in pl), 'rest fixes', sum(r.get('cf_rest') == 0 for r in pl),
              'third action better', sum(int(r.get('third_better', 0)) for r in pl),
              'A estimate higher', sum(1 for r in pl if 'p_a' in r and r['p_a'] > r['p_b'] + .03),
              'B estimate higher', sum(1 for r in pl if 'p_a' in r and r['p_b'] > r['p_a'] + .03))


if __name__ == '__main__':
    main()
