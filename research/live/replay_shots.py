"""Offline replay of saved live screenshots through the live runner's own recognition code (no game, no clicks).

capture.grab is replaced by "copy this saved screenshot", so look.look / game.money / auto.price / the runner's
popup, name, price and slot code run unchanged. Expected answers come from what the game actually did, not from
the OCR of that moment:
  popup   sell / inspect popups: which knower the popup shows (sold card, or 加冕 for the three mis-clicks of game 9,
          checked by eye), the sell price = refund actually credited (or floor(paid/2) for inspect-only popups)
  after   screen after a sale: knower count = held before - 1, balance = balance before + refund
  list    calibration list screens: knower count x/6 and the first-slot position (label + 48 = 280 +- 3)
  buy     the shop screen right before a verified purchase: the bought item's name in that slot, its price =
          coins actually spent; for plain buys also the balance before
  shop    every other shop screen: regression only (today's parse vs the parse logged live)
  python replay_shots.py build      # writes replay_cases.json from release_runs/*.jsonl
  python replay_shots.py run [--kinds popup after list buy shop] [--limit N]
"""
import argparse, glob, json, os, re, shutil, sys, time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES = HERE / 'replay_cases.json'
SHOTS = HERE / 'shots'
MISCLICK_SHOWN = '加冕'          # game 9 (3584cf): the click at y=469 opened 加冕 (screenshot checked)


def build():
    cases = []
    for f in sorted(glob.glob(str(HERE / 'release_runs' / '*.jsonl'))):
        rid = Path(f).stem
        rows = [json.loads(l) for l in open(f, encoding='utf8')]
        held, last_shop = None, None
        # a resumed read-only probe has no shop record before it: it inspected every held knower in a row
        probe = [r['knower']['name'] for r in rows if r['event'] == 'knower_inspect']
        for i, r in enumerate(rows):
            if r.get('knowers') and r['event'] in ('shop_screen', 'buy', 'hand'):
                held = [k['name'] for k in r['knowers']]
            if r['event'] == 'shop_screen' and r.get('shot'):
                last_shop = r
                cases.append(dict(kind='shop', run=rid, shot=r['shot'], seq=r['seq'], arm=r['arm'],
                                  logged=[{k: q.get(k) for k in ('slot', 'name', 'price', 'fated', 'editions', 'empty')}
                                          for q in r['slots_parsed']]))
            if r['event'] in ('sell_popup', 'knower_inspect'):
                k = r['knower']
            if r['event'] in ('sell_popup', 'knower_inspect') and r.get('shot'):
                nxt = next((x for x in rows[i + 1:i + 4] if x['event'] == 'sell_result'), None)
                shown, refund = None, None
                if nxt and nxt.get('sold'):
                    shown, refund = k['name'], nxt['refund']
                elif rid.endswith('3584cf'):
                    shown, refund = MISCLICK_SHOWN, None
                elif r['event'] == 'knower_inspect' or r.get('name_in_popup'):
                    shown, refund = k['name'], k['paid'] // 2 if isinstance(k.get('paid'), int) else None
                if shown is None:
                    continue                    # popup did not open (pre-experiment toggle): no answer to check
                cases.append(dict(kind='popup', run=rid, shot=r['shot'], seq=r['seq'], held=held or probe, y=r['y'],
                                  shown=shown, refund=refund))
            if r['event'] == 'sell_result' and r.get('sold') and r.get('shot'):
                # the held list is only refreshed at shop records: count the sales since then
                held = held[:]; held.remove(k['name']) if k['name'] in held else None
                cases.append(dict(kind='after', run=rid, shot=r['shot'], seq=r['seq'], count=len(held),
                                  money=r['before'] + r['refund']))
            if r['event'] == 'calibration':
                held = [x['expected'] for x in r['rows']]
            if r['event'] == 'calibration' and r.get('shot'):
                cases.append(dict(kind='list', run=rid, shot=r['shot'], seq=r['seq'], count=r['count']))
            if r['event'] == 'buy' and last_shop is not None and isinstance(r.get('before'), int):
                it = r['item']
                c = dict(kind='buy', run=rid, shot=last_shop['shot'], seq=last_shop['seq'], name=it['name'],
                         price=r['before'] - r['after'])
                if r.get('action') in ('buy', 'cal_buy') and last_shop.get('money') == r['before']:
                    c['money'] = r['before']
                cases.append(c)
            if r['event'] == 'log' and r['arm'] == 'B' and last_shop is not None:
                m = re.match(r'买入 (\S+) (\d+) (\d+)', r['msg'])
                if m:
                    cases.append(dict(kind='buy', run=rid, shot=last_shop['shot'], seq=last_shop['seq'],
                                      name=m[1], price=int(m[2])))
    json.dump(cases, open(CASES, 'w', encoding='utf8'), ensure_ascii=False, indent=0)
    print('cases', Counter(c['kind'] for c in cases))


# ------------------------------------------------------------------ replay
def setup():
    sys.argv = sys.argv[:1]
    import run_release as R
    import capture, look, game
    cur = {}

    def grab(path=None, *a, **kw):
        from PIL import Image
        im = Image.open(cur['file']).convert('RGB')
        out = path or look.SHOT
        im.save(out)
        return out, dict(left=0, top=0, width=1920, height=1080)
    capture.grab = grab
    return R, look, game, cur


def run(kinds, limit):
    R, look, game, cur = setup()
    cases = [c for c in json.load(open(CASES, encoding='utf8')) if c['kind'] in kinds]
    shot_cache = {}
    res, fails = Counter(), []
    t0 = time.time()
    for n, c in enumerate(cases[:limit] if limit else cases):
        f = SHOTS / c['run'] / c['shot']
        if not f.exists():
            res[(c['kind'], 'missing')] += 1; continue
        cur['file'] = str(f)
        key = (str(f),)
        if key not in shot_cache:
            shot_cache.clear()
            shot_cache[key] = look.look()[0]
        ls = shot_cache[key]
        look.SHOT_file = str(f)
        ok, got = True, {}
        if c['kind'] == 'popup':
            y = c['y']
            pop = [l for l in ls if 400 < l['cx'] < 690 and y - 90 < l['cy'] < y + 230]
            name, how = R.match_name(pop, c['held'])
            btn = next((l for l in pop if l['t'].replace(' ', '') == '出售'), None)
            price = None
            if btn:
                m = re.search(r'(\d{1,2})', btn['t']); price = int(m[1]) if m else None
                if price is None:
                    near = [l for l in pop if abs(l['cy'] - btn['cy']) < 20 and re.fullmatch(r'\+?\d{1,2}', l['t'].strip())]
                    price = int(near[0]['t'].strip('+')) if near else None
                if price is None:
                    from PIL import Image
                    Image.open(f).convert('RGB').save(look.SHOT)
                    price = R.sell_price_crop(btn)
            got = dict(name=name, how=how, btn=bool(btn), price=price)
            ok = name == c['shown'] and btn is not None and (c['refund'] is None or price == c['refund'])
        elif c['kind'] == 'after':
            t = R.pilot.text(ls); m = re.search('知情者([0-9])/([0-9])', t)
            money = game.money()
            got = dict(count=int(m[1]) if m else None, money=money)
            ok = got['count'] == c['count'] and money == c['money']
        elif c['kind'] == 'list':
            t = R.pilot.text(ls); m = re.search('知情者([0-9])/([0-9])', t)
            y0 = R.knower_slot_y(ls)
            got = dict(count=int(m[1]) if m else None, y0=y0)
            ok = got['count'] == c['count'] and y0 is not None and abs(y0 - 280) <= 3
        elif c['kind'] == 'buy':
            if 'money' in c:
                money = game.money(); got['money'] = money
                ok = money == c['money']
            items = R.screen_items(ls)
            hit = [(it, q) for it, q in items if q.get('name') == c['name']]
            got['slot'] = [(q['slot'], q.get('price')) for _, q in hit]
            ok = ok and any(q.get('price') == c['price'] for _, q in hit)
        elif c['kind'] == 'shop':
            game.money()                                  # auto.price reads the money frame (as in pilot.shop)
            items = R.screen_items(ls)
            now = [{k: q.get(k) for k in ('slot', 'name', 'price', 'fated', 'editions', 'empty')} for _, q in items]
            diff = [(a, b) for a, b in zip(c['logged'], now) if a != b]
            got = dict(diff=diff)
            ok = not diff
        res[(c['kind'], 'ok' if ok else 'FAIL')] += 1
        if not ok:
            fails.append(dict(c, got=got))
        if n % 25 == 0:
            print(n, dict(res), round(time.time() - t0), flush=True)
    out = HERE / 'replay_results.json'
    json.dump(dict(summary={f'{a}:{b}': v for (a, b), v in res.items()}, fails=fails), open(out, 'w', encoding='utf8'),
              ensure_ascii=False, indent=1, default=str)
    print('RESULT', dict(res)); print('fails ->', out)
    return res, fails


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['build', 'run'])
    ap.add_argument('--kinds', nargs='+', default=['popup', 'after', 'list', 'buy', 'shop'])
    ap.add_argument('--limit', type=int)
    a = ap.parse_args()
    build() if a.cmd == 'build' else run(a.kinds, a.limit)
