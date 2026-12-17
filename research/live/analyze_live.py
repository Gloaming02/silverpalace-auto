"""Analyse live collector runs (research/live/runs/*.jsonl) -> CSVs in research/live/data and a text report.

Instance identity: one knower shown in one slot of one shop visit, until a reroll replaces the screen.
Rescans and after-buy screens repeat the same instances and are NOT counted again.
Run: python research/live/analyze_live.py  (writes data/*.csv and data/live_report.txt)
"""
import csv, json, glob, math, re, sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / 'data'; OUT.mkdir(exist_ok=True)
SUR = {'恐惧': 2, '狡猾': 3, '愉悦': 5}
SLOTN = ['TL', 'TR', 'BL', 'BR']

def wilson(k, n, z=1.96):
    if not n: return (None, None)
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n); h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (round((c - h) / d, 3), round((c + h) / d, 3))

def load():
    runs = {}
    for f in sorted(glob.glob(str(HERE / 'runs' / '*.jsonl'))):
        rows = [json.loads(l) for l in open(f, encoding='utf8') if l.strip()]
        runs[rows[0]['run_id']] = rows
    return runs

def rnum(r):
    try: return int(str(r).split('/')[0])
    except Exception: return None

def main():
    runs = load()
    rep = []
    P = lambda *a: rep.append(' '.join(map(str, a)))
    inst_rows, screen_rows, hand_rows, round_rows, run_rows = [], [], [], [], []
    for rid, rows in runs.items():
        start = next(r for r in rows if r['event'] == 'run_start')
        ends = [r for r in rows if r['event'] == 'run_end']
        end = ends[-1] if ends else None
        epoch = defaultdict(int); seen = set()
        for r in rows:
            if r['event'] != 'shop_screen' or r.get('duplicate'): continue
            rd = rnum(r['round'])
            if r['screen_type'] == 'reroll': epoch[rd] += 1
            kinds = [s['kind'] or ('empty' if s['empty'] else 'unread') for s in r['slots']]
            screen_rows.append(dict(run=rid, round=rd, seq=r['seq'], screen=r['visit_screen'], type=r['screen_type'],
                                    money=r['money'], epoch=epoch[rd], kinds='|'.join(kinds),
                                    names='|'.join(str(s['name']) for s in r['slots']),
                                    held='|'.join(k.get('name', '') for k in r['state']['knowers']),
                                    knower_count='/'.join(r['knower_count'] or [])))
            for i, s in enumerate(r['slots']):
                if s['empty'] or not s['name']: continue
                key = (rid, rd, epoch[rd], i, s['name'])
                if key in seen: continue
                seen.add(key)
                price = s['price_full'] or s['price_crop']
                ed = s['editions'][0] if len(s['editions']) == 1 else ('multi' if s['editions'] else 'none')
                inst_rows.append(dict(run=rid, char=start['char'], difficulty=start['difficulty'], round=rd, epoch=epoch[rd],
                                      first_type=r['screen_type'], slot=SLOTN[i], name=s['name'], kind=s['kind'],
                                      rarity=s['rarity'] or '', price=price or '', price_full=s['price_full'] or '',
                                      price_crop=s['price_crop'] or '', edition=ed, edition_words='|'.join(s['edition_words']),
                                      fated=int(bool(s['fated'])), held_n=len(r['state']['knowers']),
                                      held='|'.join(k.get('name', '') for k in r['state']['knowers']), desc=s['desc'][:120]))
        # hands -> score check and plays left at round end
        hs = [r for r in rows if r['event'] == 'hand']
        for a, b in zip(hs, hs[1:] + [None]):
            same = b is not None and b['round'] == a['round']
            actual = (b['score_now'] - a['score_now']) if same and a['score_now'] is not None and b['score_now'] is not None else None
            hand_rows.append(dict(run=rid, round=rnum(a['round']), plays_left=a['plays_left'], discards_left=a['discards_left'],
                                  action=a['action'], hand_type=a['hand_type'], pred=a['pred_score'], actual=actual if a['action'] == 'play' and actual is not None else '',
                                  censored=int(a['action'] == 'play' and not same), need=a['need'], target=a['target'],
                                  knowers='|'.join(a['knowers'])))
        last = {}
        for h in hs:
            last[rnum(h['round'])] = h
        vic = {rnum(r['round']): r for r in rows if r['event'] == 'victory'}
        firsts = {}; lasts = {}
        for r in rows:
            if r['event'] == 'shop_screen' and not r.get('duplicate') and r['money'] is not None:
                rd = rnum(r['round']); firsts.setdefault(rd, r['money']); lasts[rd] = r['money']
        for rd, h in sorted(last.items()):
            left = h['plays_left'] - (1 if h['action'] == 'play' else 0)
            v = vic.get(rd, {})
            prev_after = lasts.get(rd - 1, 5 if rd == 1 else None)
            got = firsts.get(rd)
            pred = (3 + left + min(5, prev_after // 5)) if prev_after is not None else None
            round_rows.append(dict(run=rid, round=rd, plays_left_end=left, money_before=prev_after, money_shop=got,
                                   income=(got - prev_after) if got is not None and prev_after is not None else '',
                                   formula=pred if pred is not None else '', win_bonus=v.get('win_bonus'),
                                   plays_bonus=v.get('plays_bonus'), interest=v.get('interest')))
        hk = [len(r['state']['knowers']) for r in rows if r['event'] == 'shop_screen']
        run_rows.append(dict(run=rid, char=start['char'], difficulty=start['difficulty'],
                             result=end['result'] if end else 'running', last_round=end['last_round'] if end else '',
                             final_knowers='|'.join(k.get('name', '') for k in (end or rows[-1]).get('state', {}).get('knowers', [])) if end else '',
                             shop_screens=sum(1 for r in rows if r['event'] == 'shop_screen' and not r.get('duplicate')),
                             pauses=sum(1 for r in rows if r['event'] == 'pause'),
                             errors=sum(1 for r in rows if r['event'] == 'collector_error')))
    for name, data in [('live_instances', inst_rows), ('live_screens', screen_rows), ('live_hands', hand_rows),
                       ('live_rounds', round_rows), ('live_runs', run_rows)]:
        if data:
            with open(OUT / f'{name}.csv', 'w', newline='', encoding='utf-8-sig') as f:
                w = csv.DictWriter(f, fieldnames=list(data[0])); w.writeheader(); w.writerows(data)

    P('== runs'); [P(r) for r in run_rows]
    K = [r for r in inst_rows if r['kind'] == 'knower']
    P(f'\n== knower instances {len(K)} (lagers {sum(r["kind"]=="lager" for r in inst_rows)}, seals {sum(r["kind"]=="seal" for r in inst_rows)}, unread {sum(not r["kind"] for r in inst_rows)})')
    ed = Counter(r['edition'] for r in K); n_ed = sum(v for k, v in ed.items() if k != 'none')
    P('editions', dict(ed), f'rate {n_ed}/{len(K)} = {n_ed/max(1,len(K)):.3f} CI {wilson(n_ed, len(K))}')
    P('loose edition words without knower-format match', Counter(r['edition_words'] for r in K if r['edition'] == 'none' and r['edition_words'] and r['edition_words'] != '宿命'))
    by_stage = defaultdict(Counter)
    for r in K: by_stage['r1-3' if r['round'] <= 3 else 'r4-8' if r['round'] <= 8 else 'r9-14'][r['edition'] != 'none'] += 1
    P('edition by stage', {k: f'{v[True]}/{v[True]+v[False]}' for k, v in sorted(by_stage.items())})
    fat = sum(r['fated'] for r in K); P(f'宿命 {fat}/{len(K)} = {fat/max(1,len(K)):.3f} CI {wilson(fat, len(K))}')
    # price consistency: base = price - surcharge, per name; 宿命 vs not
    base = defaultdict(Counter)
    for r in K:
        if r['price'] != '' and r['edition'] in ('none', '恐惧', '狡猾', '愉悦'):
            base[r['name']][(int(r['price']) - SUR.get(r['edition'], 0), r['fated'])] += 1
    incons = {n: dict(c) for n, c in base.items() if len({b for b, _ in c}) > 1}
    P('names with >1 implied base price (price-surcharge):', incons)
    fp = defaultdict(set)
    for n, c in base.items():
        for (b, f) in c: fp[n].add((b, f))
    both = {n: sorted(v) for n, v in fp.items() if {f for _, f in v} == {0, 1}}
    P('names seen both fated and not, (base,fated):', both)
    pf = [(r['price_full'], r['price_crop']) for r in inst_rows if r['price_full'] != '' and r['price_crop'] != '']
    P('price full-OCR vs crop agree', sum(a == b for a, b in pf), '/', len(pf))
    # layout
    S = [r for r in screen_rows if r['type'] in ('first', 'reroll')]
    pos = [Counter(r['kinds'].split('|')[i] for r in S) for i in range(4)]
    P('\n== layout on first/reroll screens', len(S), {SLOTN[i]: dict(pos[i]) for i in range(4)})
    top = Counter(k for r in S for k in r['kinds'].split('|')[:2])
    P('top-slot types', dict(top), {k: round(v / max(1, sum(top.values())), 3) for k, v in top.items()})
    kn_per = Counter(sum(k == 'knower' for k in r['kinds'].split('|')) for r in S); P('knowers per fresh screen', dict(kn_per))
    # owned exclusion and duplicates
    held_hits = sum(1 for r in K if r['name'] in r['held'].split('|'))
    P('instances whose name is already held:', held_hits, 'of', len(K))
    dup = sum(1 for r in S if len([n for n, k in zip(r['names'].split('|'), r['kinds'].split('|')) if k == 'knower']) !=
              len({n for n, k in zip(r['names'].split('|'), r['kinds'].split('|')) if k == 'knower'}))
    P('screens with duplicate knower names:', dup)
    rar = Counter(r['rarity'] or '?' for r in K); P('rarity', dict(rar))
    # rerolls
    P('\n== rerolls (money before click -> money on reroll screen)')
    for rid, rows in runs.items():
        prev = None
        for r in rows:
            if r['event'] == 'shop_screen' and not r.get('duplicate'):
                if r['screen_type'] == 'reroll' and prev is not None:
                    P(' ', rid[-6:], r['round'], 'cost', (prev - r['money']) if r['money'] is not None else '?', 'nth', r['visit_screen'])
                prev = r['money']
    # economy
    R = [r for r in round_rows if r['income'] != '' and r['formula'] != '']
    ok = sum(r['income'] == r['formula'] for r in R)
    P(f'\n== income formula 3+plays_left+min(5,money//5): {ok}/{len(R)} match')
    for r in R:
        if r['income'] != r['formula']: P('  mismatch', r)
    vb = Counter((r['win_bonus'], r['plays_bonus'] == r['plays_left_end'] if r['plays_bonus'] is not None else None) for r in round_rows)
    P('victory page (win_bonus, plays_bonus==plays_left):', dict(vb))
    # scoring
    H = [r for r in hand_rows if r['action'] == 'play' and r['actual'] not in ('', None) and r['pred']]
    err = [(r['actual'] - r['pred']) / r['pred'] for r in H]
    within = sum(abs(e) <= .01 for e in err)
    P(f'\n== score model: {within}/{len(H)} uncensored plays within 1%;',
      f'under {sum(e > .01 for e in err)} over {sum(e < -.01 for e in err)}; censored (last play of a round) {sum(r["censored"] for r in hand_rows)}')
    for r, e in zip(H, err):
        if abs(e) > .01: P('  ', r['run'][-6:], r['round'], r['hand_type'], 'pred', r['pred'], 'actual', r['actual'], f'{e:+.1%}', r['knowers'])
    (OUT / 'live_report.txt').write_text('\n'.join(map(str, rep)), encoding='utf8')
    print('\n'.join(map(str, rep)))

if __name__ == '__main__':
    main()
