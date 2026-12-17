"""Prices, editions, rarity and 宿命 from whole-screen OCR (PP-OCRv6, row-major text) of the monitored runs
rose / afu / afu2, plus slot positions from afu2/shops.jsonl coordinates.

  python research/parse_fulltext.py --runs <Codex work dir>

Writes research/data/fulltext_items.csv (one row per item per distinct screen) and
research/data/coord_slots.csv (afu2: slot of every title from its pixel position).
Only shop screens are read. Account ids are masked. Screens are aligned to auto.log shop lines by time and item set
to get the round and whether the screen is a first screen, a reroll or a post-purchase remainder.
"""
import argparse, csv, json, os, re, sys
from collections import Counter
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from names import norm, LAGERS, SEALS, RARITY
from build_dataset import seconds, UID

DATA = os.path.join(HERE, 'data')
# Knower edition lines read '恐惧：传闻+50', '狡猾：可信度+10', '愉悦：可信度x1.5'. Seal texts such as
# '(狡猾:+10可信度)' (矫饰), '(恐惧:+50传闻)' (威慑), '(愉悦：x1.5可信度)' (取悦) must not match.
EDITION = [('恐惧', re.compile(r'恐惧[：:]\s*传闻')), ('狡猾', re.compile(r'狡猾[：:]\s*可信')),
           ('愉悦', re.compile(r'[愉怵]悦[：:]\s*可信'))]


def known_names():
    names = set(LAGERS) | set(SEALS)
    with open(os.path.join(DATA, 'shop_screens.csv'), encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            names.update(n for n in r['items'].split('|') if n)
    return names


def title(tok, vocab):
    kind, n = norm(tok)
    if kind == 'rarity':
        return 'rarity', n
    return (kind, n) if n in vocab else (None, None)


def parse_screen(text, vocab):
    toks = [t.strip() for t in UID.sub('<id>', text).split('|')]
    if '桌边服务' not in toks or '下一回合' not in toks:
        return None
    start = toks.index('桌边服务') + 1
    buys = [i for i, t in enumerate(toks) if t in ('购买', '购头')]
    # rows: row 1 = tokens from start until the second 购买 of row 1 ... use the first title of row 2 as the split:
    # row-2 titles come after the first two price/buy pairs.
    items = []
    row = 0; seg = []; segments = [[], []]
    buy_seen = 0
    first_buy = buys[0] if buys else len(toks)
    row1_buys = 2 - sum(1 for i in range(start, first_buy) if toks[i] == '暂无道具')
    for i in range(start, len(toks)):
        t = toks[i]
        if t in ('购买', '购头'):
            buy_seen += 1
            continue
        if t in ('更换', '下一回合'):
            break
        segments[0 if buy_seen < row1_buys else 1].append((i, t))
    # Row 1 has 2 buy buttons unless a slot is empty (暂无道具). Count them per row.
    out = []
    for r, seg in enumerate(segments):
        titles = []
        for i, t in seg:
            kind, n = title(t, vocab)
            if kind == 'rarity':
                if titles and titles[-1]['kind'] == 'knower' and not titles[-1]['rarity']:
                    titles[-1]['rarity'] = n
            elif kind:
                titles.append(dict(row=r, name=n, kind=kind, rarity='', idx=i))
        text_row = '|'.join(t for _, t in seg)
        prices = []
        for i, t in seg:
            if i + 1 < len(toks) and toks[i + 1] in ('购买', '购头'):
                d = re.sub(r'\D', '', t)
                prices.append(int(d) if d else None)
        empties = text_row.count('暂无道具')
        eds = [name for name, rx in EDITION if rx.search(text_row)]
        fated = '宿命' in text_row
        out.append(dict(titles=titles, prices=prices, empties=empties, editions=eds, fated=fated, text=text_row))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--runs', default='C:/Users/huz/Documents/Codex/2026-12-16/https-space-bilibili-com-478355979-image/work')
    a = p.parse_args()
    vocab = known_names()
    obs = list(csv.DictReader(open(os.path.join(DATA, 'shop_observations.csv'), encoding='utf-8-sig')))
    games = list(csv.DictReader(open(os.path.join(DATA, 'games.csv'), encoding='utf-8-sig')))
    rows = []; seen = set()
    for run in ('rose', 'afu', 'afu2'):
        g = next(x for x in games if x['label'].endswith(f' {run} V6'))
        gobs = [o for o in obs if o['game'] == g['game'] and o['format'] == 'list']
        path = os.path.join(a.runs, run, 'screens.jsonl')
        for line in open(path, encoding='utf-8'):
            t, engine, text = json.loads(line)
            if '桌边服务' not in text:
                continue
            parsed = parse_screen(text, vocab)
            if not parsed:
                continue
            names = Counter(x['name'] for r in parsed for x in r['titles'])
            # align with auto.log: nearest shop line (<=4 s) with the same item multiset
            best = None
            for o in gobs:
                dt = abs(seconds(o['time']) - seconds(t))
                if dt <= 6 and Counter(n for n in o['items'].split('|') if n) == names:
                    if best is None or dt < best[0]:
                        best = (dt, o)
            o = best[1] if best else None
            key = (run, o['line'] if o else t, tuple(sorted(names.elements())))
            if key in seen:
                continue
            seen.add(key)
            for r, info in enumerate(parsed):
                knowers = [x for x in info['titles'] if x['kind'] == 'knower']
                for j, x in enumerate(info['titles']):
                    slot = ('T' if r == 0 else 'B') + ('L' if j == 0 and len(info['titles']) + info['empties'] == 2 else
                                                       'R' if j == 1 or len(info['titles']) + info['empties'] != 2 else '?')
                    if len(info['titles']) + info['empties'] != 2:
                        slot = ('T' if r == 0 else 'B') + '?'
                    price = info['prices'][j] if len(info['prices']) == len(info['titles']) else None
                    single = x['kind'] == 'knower' and len(knowers) == 1
                    rows.append(dict(run=run, time=t, log_line=o['line'] if o else '', kind=o['kind'] if o else '',
                                     round_won=o['round_won'] if o else '', slot=slot, name=x['name'], type=x['kind'],
                                     rarity=x['rarity'], price=price,
                                     editions_in_row='+'.join(info['editions']),
                                     knowers_in_row=len(knowers),
                                     edition=('+'.join(info['editions']) or 'none') if single else ('' if x['kind'] == 'knower' else 'n/a'),
                                     fated=(int(info['fated']) if single else '') if x['kind'] == 'knower' else 'n/a'))
    fields = list(rows[0].keys())
    with open(os.path.join(DATA, 'fulltext_items.csv'), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fields); w.writeheader(); w.writerows(rows)
    print('items', len(rows), 'screens', len(seen), Counter(r['kind'] for r in rows))

    # afu2 coordinates: slot from title pixel position, for every logged scan
    out = []
    for line in open(os.path.join(a.runs, 'afu2', 'shops.jsonl'), encoding='utf-8'):
        rec = json.loads(line)
        for t, x, y in rec['ls']:
            kind, n = title(t, vocab)
            if kind in ('lager', 'seal', 'knower') and (abs(y - 309) < 12 or abs(y - 531) < 12):
                out.append(dict(time=rec['time'], round=rec['st'].get('cur_round'), name=n, type=kind,
                                slot=('T' if y < 420 else 'B') + ('L' if x < 900 else 'R'), x=x, y=y))
    with open(os.path.join(DATA, 'coord_slots.csv'), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, list(out[0].keys())); w.writeheader(); w.writerows(out)
    print('coord titles', len(out), Counter((r['slot'], r['type']) for r in out))


if __name__ == '__main__':
    main()
