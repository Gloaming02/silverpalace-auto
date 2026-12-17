"""Compare generated shops (old independent model, structured model) with the real screens.
  python research/validate_shop.py [-n 20000]
Writes research/data/shop_validation.csv.
"""
import argparse, csv, os, random, sys
from collections import Counter
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, ROOT]
import market, simulate, shop_model
from names import LAGERS, SEALS, norm

WANT = set(market.WEIGHTS)


def kind(name):
    k, _ = norm(name)
    return {'lager': 'l', 'seal': 's'}.get(k, 'k')


def stats(screens):
    """screens: list of lists of (name, price or None, edition flag or None)."""
    n = len(screens)
    c = Counter()
    for sc in screens:
        ks = [x for x in sc if kind(x[0]) == 'k']
        cand = [x for x in ks if x[0] in WANT]
        c['knowers'] += len(ks); c['lagers'] += sum(kind(x[0]) == 'l' for x in sc)
        c['seals'] += sum(kind(x[0]) == 's' for x in sc)
        c['candidates'] += len(cand); c['has_candidate'] += bool(cand)
        c['no_lager'] += not any(kind(x[0]) == 'l' for x in sc)
        c['no_knower'] += not ks
        c['cand_price'] += sum(x[1] for x in cand if x[1]); c['cand_priced'] += sum(1 for x in cand if x[1])
        c['edition'] += sum(1 for x in ks if x[2]); c['edition_known'] += sum(1 for x in ks if x[2] is not None)
    return {
        'screens': n,
        'knowers/screen': round(c['knowers'] / n, 3), 'lagers/screen': round(c['lagers'] / n, 3),
        'seals/screen': round(c['seals'] / n, 3), 'bot candidates/screen': round(c['candidates'] / n, 3),
        'P(>=1 candidate)': round(c['has_candidate'] / n, 3), 'P(no lager)': round(c['no_lager'] / n, 3),
        'P(no knower)': round(c['no_knower'] / n, 3),
        'candidate mean price': round(c['cand_price'] / c['cand_priced'], 2) if c['cand_priced'] else '',
        'knower edition share': round(c['edition'] / c['edition_known'], 3) if c['edition_known'] else '',
    }


def generated(draw, n, seed=1):
    rng = random.Random(seed); out = []
    for _ in range(n):
        out.append([(x['name'], x['price'], bool(x['desc'] and any(e in x['desc'] for e in ('恐惧', '狡猾', '愉悦'))))
                    for x in draw(rng)])
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('-n', type=int, default=20000); a = ap.parse_args()
    with open(os.path.join(HERE, 'data', 'shop_screens.csv'), encoding='utf-8-sig') as f:
        real = [r for r in csv.DictReader(f) if r['kind'] in ('first', 'reroll') and r['n_items'] == '4']
    real_sc = [[(n, None, None) for n in r['items'].split('|')] for r in real]
    st = dict(knowers=[])
    old = generated(lambda rng: [simulate.draw_offer(rng) for _ in range(4)], a.n)
    new = generated(lambda rng: shop_model.StructuredShop().draw(rng, st), a.n)
    rows = [dict(source='real (all eras, 4-item first+reroll)', **stats(real_sc)),
            dict(source='old simulator (independent, cards.json seen weights)', **stats(old)),
            dict(source='structured model', **stats(new))]
    with open(os.path.join(HERE, 'data', 'shop_validation.csv'), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    for r in rows:
        print(r)
    # name-level frequency check (structured vs real), knowers only
    rk = Counter(n for sc in real_sc for n, *_ in sc if kind(n) == 'k')
    nk = Counter(n for sc in new for n, *_ in sc if kind(n) == 'k')
    ok = Counter(n for sc in old for n, *_ in sc if kind(n) == 'k')
    tot_r, tot_n, tot_o = len(real_sc), len(new), len(old)
    print('candidate per-screen rates  name: real / structured / old')
    for nm in sorted(WANT, key=lambda x: -rk[x]):
        print(f'  {nm}: {rk[nm] / tot_r:.3f} / {nk[nm] / tot_n:.3f} / {ok[nm] / tot_o:.3f}')


if __name__ == '__main__':
    main()
