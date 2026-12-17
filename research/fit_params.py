"""Estimate shop-generation parameters from research/data/*.csv and write research/shop_params.json.
Prints every table the report quotes, with counts, so each number can be traced.

  python research/fit_params.py
"""
import csv, json, math, os, sys
from collections import Counter, defaultdict
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE); sys.path.insert(0, ROOT)
from names import LAGERS, SEALS

DATA = os.path.join(HERE, 'data')
SURCHARGE = {'恐惧': 2, '狡猾': 3, '愉悦': 5}


def load(name):
    with open(os.path.join(DATA, name), encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def wilson(k, n, z=1.96):
    if not n:
        return (0, 1)
    p = k / n; d = 1 + z * z / n
    c = p + z * z / (2 * n); r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return round((c - r) / d, 3), round((c + r) / d, 3)


def base_prices(verbose=False):
    """Base price per knower: verified purchase price minus the edition surcharge read from the bot's record.
    Only purchases logged by 买入 carry the record; 交易待核实 rows have no edition info and are skipped."""
    est = defaultdict(Counter); checks = []
    for b in load('purchases.csv'):
        if b['is_lager'] == 'True' or not b['verified_price'] or b['source'] != '买入' or b['name'] in SEALS:
            continue
        price = int(b['verified_price']); ed = b['edition']
        if ed and '+' in ed:
            continue
        est[b['name']][price - SURCHARGE.get(ed, 0)] += 1
        checks.append((b['name'], price, ed))
    base = {k: min(v) for k, v in est.items()}
    bad = [(n, p, e, base[n]) for n, p, e in checks if p - SURCHARGE.get(e, 0) != base[n]]
    # displayed prices (whole-screen OCR) for names never bought: the minimum is a base unless every sighting had an edition
    for r in load('fulltext_items.csv'):
        if r['type'] == 'knower' and r['price'] and r['name'] not in base:
            base.setdefault('_disp_' + r['name'], []).append(int(r['price']))
    for k in [k for k in base if k.startswith('_disp_')]:
        base[k[6:]] = min(base.pop(k))
    if verbose:
        print('purchases used', len(checks), 'inconsistent with base+surcharge:', bad)
    return base


def main():
    screens = [r for r in load('shop_screens.csv') if r['kind'] in ('first', 'reroll')]
    obs = load('shop_observations.csv')
    buys = load('purchases.csv')
    full = load('fulltext_items.csv')
    coords = load('coord_slots.csv')
    out = {}

    print('== 1. slot structure')
    v6 = [r for r in screens if r['era'] == 'v6' and r['n_items'] == '4']
    pat = Counter(r['kinds'] for r in v6)
    pos34 = sum(1 for r in v6 if r['kinds'].split('|')[2:] == ['l', 's'])
    print(f'v6 4-item screens (RapidOCR row-major order): {len(v6)}; position 3 lager and 4 seal: {pos34}')
    allfull = [r for r in screens if r['n_items'] == '4']
    both = sum(1 for r in allfull if 'l' in r['kinds'] and 's' in r['kinds'])
    print(f'all eras, order-free: {both}/{len(allfull)} screens contain >=1 lager and >=1 seal')
    knower_low = sum(1 for r in v6 if 'k' in r['kinds'].split('|')[2:])
    print(f'knowers in bottom row (v6): {knower_low}')
    cs = Counter((r['slot'], r['type']) for r in coords)
    print('afu2 pixel slots:', dict(cs))
    top = Counter(t for r in v6 for t in r['kinds'].split('|')[:2])
    n = sum(top.values())
    out['top_types'] = {t: round(top[t] / n, 4) for t in 'kls'}; out['top_n'] = n
    print('top-slot types', dict(top), out['top_types'], {t: wilson(top[t], n) for t in 'kls'})
    pairs = Counter(tuple(r['kinds'].split('|')[:2]) for r in v6)
    print('TL/TR pairs (obs vs independent):',
          {a + b: (pairs[(a, b)], round(len(v6) * top[a] / n * top[b] / n, 1)) for a in 'kls' for b in 'kls'})

    print('== 2. reroll')
    cost = Counter(); idx = Counter(); kept_bottom = 0; rr = 0
    prev = None
    for o in obs:
        if o['format'] != 'list':
            continue
        if o['kind'] == 'first':
            idx[o['visit']] = 0
        if o['kind'] == 'reroll':
            idx[o['visit']] += 1
            cost[(idx[o['visit']], int(o['prev_money']) - int(o['money']))] += 1
            if prev and prev['visit'] == o['visit'] and o['era'] == 'v6':
                rr += 1
                kept_bottom += o['items'].split('|')[2:] == prev['items'].split('|')[2:]
        prev = o
    print('reroll (index, cost):', dict(cost), f'; v6 rerolls keeping the same bottom row: {kept_bottom}/{rr}')
    out['reroll'] = {'base': 4, 'step': 1, 'regenerates': 'all four slots, bought slots refilled'}

    print('== 3. knower names and rarity')
    rarity = {}; count = Counter()
    for r in screens:
        for nm, k, ra in zip(r['items'].split('|'), r['kinds'].split('|'), r['rarity'].split('|')):
            if k == 'k':
                count[nm] += 1
                if ra:
                    rarity.setdefault(nm, set()).add(ra)
    multi = {k: v for k, v in rarity.items() if len(v) > 1}
    print(f'{len(count)} knower names, {sum(count.values())} appearances; names with >1 rarity tag: {multi}')
    rar = {k: next(iter(v)) for k, v in rarity.items()}
    per = defaultdict(list)
    for nm, c in count.items():
        per[rar.get(nm, '?')].append(c)
    for k, v in per.items():
        print(f'  {k}: {len(v)} names, {sum(v)} appearances, {sum(v) / len(v):.2f} per name')

    print('== 4. owned knowers offered again')
    held = defaultdict(list)
    for b in buys:
        if b['name'] not in LAGERS and b['name'] not in SEALS:
            held[b['game']].append((int(b['line']), b['name']))
    expo = re_ = 0
    for r in screens:
        h = {nm for l, nm in held[r['game']] if l < int(r['line'])}
        expo += len(h)
        re_ += sum(1 for nm, k in zip(r['items'].split('|'), r['kinds'].split('|')) if k == 'k' and nm in h)
    per_name = sum(count.values()) / len(screens) / len(count)
    print(f'held-name exposures {expo}, reappearances {re_}, expected without exclusion ~{expo * per_name:.1f}')
    dup = sum(1 for r in screens for nm, c in Counter(n for n, k in zip(r['items'].split('|'), r['kinds'].split('|')) if k == 'k').items() if c > 1)
    kk = sum(1 for r in screens if r['kinds'].count('k') >= 2)
    print(f'same knower twice on one screen: {dup} of {kk} screens with two knowers')

    print('== 5. prices')
    lp = Counter(b['verified_price'] for b in buys if b['is_lager'] == 'True' and b['verified_price'])
    print('lager verified prices', dict(lp))
    sp = defaultdict(Counter)
    for r in full:
        if r['type'] == 'seal' and r['price']:
            sp[r['name']][int(r['price'])] += 1
    seal_price = {k: v.most_common(1)[0][0] for k, v in sp.items()}
    print('seal displayed prices', {k: dict(v) for k, v in sp.items()})
    ed_buys = defaultdict(list)
    plain = defaultdict(Counter)
    import re as _re
    log_rec = {}
    for b in buys:
        if b['verified_price'] and b['is_lager'] == 'False':
            plain[b['name']][int(b['verified_price'])] += 1
    for r in full:
        if r['type'] == 'knower' and r['price'] and r['edition'] in ('none', ''):
            plain[r['name']][int(r['price'])] += 0  # keep key; displayed price may include an unseen edition
    print('knower verified purchase prices', {k: dict(v) for k, v in plain.items()})
    out['seal_price'] = seal_price

    base_prices(verbose=True)
    print('== 6. editions and 宿命 on displayed knowers')
    inst = {}
    for r in full:
        if r['type'] == 'knower':
            inst.setdefault((r['run'], r['round_won'], r['name']), r)
    single = [r for r in inst.values() if r['edition'] != '']
    eds = Counter(r['edition'] for r in single)
    fated = Counter(r['fated'] for r in inst.values() if r['fated'] in ('0', '1'))
    print(f'distinct displayed knower instances {len(inst)}; single-knower rows {len(single)} editions {dict(eds)}')
    print(f'宿命 on single-knower rows {dict(fated)} -> {wilson(fated["1"], sum(fated.values()))}')
    return out, count, rar, seal_price


def live_update(out):
    """Fold in the 2026-12-16 live collector data (research/live/data, built by analyze_live.py).
    Editions and 宿命 come from live instances only (the log-era estimate rested on 2/21 instances).
    Top-slot types are pooled (log-era V6 screens + live first/reroll screens). Live prices minus the
    edition surcharge give base prices for knowers never bought in the logs; live counts add to name weights."""
    d = os.path.join(HERE, 'live', 'data')
    if not os.path.exists(os.path.join(d, 'live_instances.csv')):
        print('no live data'); return
    inst = list(csv.DictReader(open(os.path.join(d, 'live_instances.csv'), encoding='utf-8-sig')))
    scr = list(csv.DictReader(open(os.path.join(d, 'live_screens.csv'), encoding='utf-8-sig')))
    K = [r for r in inst if r['kind'] == 'knower']
    n = len(K); ed = Counter(r['edition'] for r in K)
    out['editions'] = {k: round(ed[k] / n, 4) for k in SURCHARGE}
    out['fated'] = round(sum(int(r['fated']) for r in K) / n, 4)
    fresh = [r for r in scr if r['type'] in ('first', 'reroll')]
    tops = Counter(k for r in fresh for k in r['kinds'].split('|')[:2])
    live_n = sum(tops.values()); old = out['top_types']; old_n = out.get('top_n', 346)
    m = {'knower': 'k', 'lager': 'l', 'seal': 's'}
    pooled = {m[k]: (tops[k] + old[m[k]] * old_n) / (live_n + old_n) for k in m}
    out['top_types'] = {k: round(v / sum(pooled.values()), 4) for k, v in pooled.items()}
    out['top_n'] = live_n + old_n
    added = 0
    for r in K:
        nm = r['name']; kn = out['knowers'].setdefault(nm, dict(count=0, rarity=r['rarity'] or '?', base=6, base_source='default'))
        if r['first_type'] in ('first', 'reroll'):
            kn['count'] += 1; added += 1
        if r['price'] and r['edition'] in ('none', *SURCHARGE) and kn['base_source'] not in ('observed',):
            kn['base'] = int(r['price']) - SURCHARGE.get(r['edition'], 0); kn['base_source'] = 'live display'
        if kn.get('rarity') in ('?', '') and r['rarity']:
            kn['rarity'] = r['rarity']
    out['notes'] = (f'editions/fated from {n} live knower instances (2026-12-16, 阿芙 III, 6 runs); top types pooled '
                    f'({live_n} live + {old_n} log slots); {added} live sightings added to name counts')
    print('live update:', out['editions'], 'fated', out['fated'], 'top', out['top_types'], out['notes'])


if __name__ == '__main__':
    out, count, rar, seal_price = main()
    # knower table: base prices from verified purchases without editions (see SHOP_RESEARCH.md table)
    with open(os.path.join(ROOT, 'cards.json'), encoding='utf-8-sig') as f:
        cards = json.load(f)
    base = base_prices()
    knowers = {}
    import re as _re
    pending = {b['name']: int(b['verified_price']) for b in load('purchases.csv')
               if b['source'] == '交易待核实' and b['verified_price']}
    for nm in sorted(set(count) | {'混沌之冠'}):
        card = cards.get(nm, {})
        if nm in base:
            b, src = base[nm], 'observed'
        elif nm in pending:
            b, src = pending[nm], 'verified purchase, edition unknown'
        elif card.get('price') and card['price'] != 99:
            # cards.json keeps one sighting's price, which may include an edition surcharge. Its desc text mixes in
            # neighbouring items, so the edition cannot be removed reliably: keep it and flag it.
            b, src = card['price'], 'cards.json (may include a surcharge)'
        else:
            b, src = 6, 'default'
        knowers[nm] = dict(count=count.get(nm, 0), rarity=rar.get(nm, '?'), base=b, base_source=src)
    seals = Counter()
    for r in load('shop_screens.csv'):
        if r['kind'] in ('first', 'reroll'):
            for nm, k in zip(r['items'].split('|'), r['kinds'].split('|')):
                if k == 's' and nm != '?印章':
                    seals[nm] += 1
    out.update(knowers=knowers, seals={k: dict(count=v, price=seal_price.get(k, 3)) for k, v in seals.items()},
               lagers={k: 3 for k in LAGERS},
               editions={'恐惧': 0.025, '狡猾': 0.025, '愉悦': 0.02}, surcharge=SURCHARGE, fated=0.3,
               notes='top_types from v6 screens; editions/fated from few displayed instances: use sensitivity runs')
    live_update(out)
    with open(os.path.join(HERE, 'shop_params.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print('wrote shop_params.json')
