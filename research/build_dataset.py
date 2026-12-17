"""Build the cleaned shop dataset from the real logs. Read-only on the inputs.

  python research/build_dataset.py --log C:/Users/huz/Documents/SilverPalace-Auto/auto.log \
      --runs C:/Users/huz/Documents/Codex/2026-12-16/https-space-bilibili-com-478355979-image/work

Outputs in research/data/:
  shop_observations.csv  every 商店 line, classified (first / reroll / after_buy / dup / subset / changed)
  shop_screens.csv       one row per distinct generated screen (first screens and rerolls only)
  purchases.csv          every purchase with the verified price when the balance moved as expected
  income.csv             money between leaving one shop and entering the next, with remaining plays
  games.csv              one row per game segment (settings, outcome)
pilot_run.txt and */start.txt are excerpts of auto.log and are NOT read (checked: 1426/1438 lines identical).
Account ids are never written: every run of 9+ digits is masked.
"""
import argparse, ast, csv, json, os, re, sys
from collections import Counter
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from names import parse_items, LAGERS

DATA = os.path.join(HERE, 'data')
UID = re.compile(r'\d{9,}')


def scrub(s):
    return UID.sub('<id>', s)


def seconds(t):
    h, m, s = map(int, t.split(':'))
    return h * 3600 + m * 60 + s


def multiset(items):
    return Counter(i['name'] for i in items)


def label_era(game):
    return 'v6' if 'V6' in game.get('label', '') or '实测' in game.get('label', '') or game.get('day', 0) >= 1 and game['start_line'] > 940 else 'old'


def parse(path):
    lines = open(path, encoding='utf-8', errors='replace').read().split('\n')
    games, obs, buys, events = [], [], [], []
    game = None; day = 0; prev_t = None
    rnd = None; won = None; visit = None; last_obs = None; between = []
    hand_state = {}
    last_ln = None

    def new_game(label, ln, t):
        nonlocal game, rnd, won, visit, last_obs
        game = dict(game=len(games), label=scrub(label), day=day, start_line=ln, start_time=t, total=None,
                    plays=Counter(), discs=Counter(), hand=Counter(), reached=0, outcome='', end_text='')
        games.append(game); rnd = None; won = None; visit = None; last_obs = None

    for ln, raw in enumerate(lines, 1):
        m = re.match(r'(\d\d:\d\d:\d\d) (.*)$', raw)
        if not m:
            continue
        t, body = m[1], m[2]
        prev_ln, last_ln = last_ln, ln
        s = seconds(t)
        if prev_t is not None and s < prev_t - 1800:
            day += 1; game = None
        prev_t = s
        if body.startswith('开新局') or (body.startswith('实测 ') and not re.search(r' \d+/\d+ ', body)):
            new_game(body, ln, t); continue
        if game is None:
            new_game('(no header)', ln, t)
        hm = re.match(r'(\d+)/(\d+) (\d+) / (\d+) 出弃 (\d+) (\d+) ((?:[2-9TJQKA][MRSF] )+)', body)
        if hm:
            r, n, me = int(hm[1]), int(hm[2]), int(hm[3])
            if rnd is not None and r < rnd and me == 0:
                new_game('(round reset)', ln, t)
            if rnd != r and me == 0:
                game['plays'][int(hm[5])] += 1; game['discs'][int(hm[6])] += 1
                game['hand'][len(hm[7].split())] += 1
            game['total'] = n; game['reached'] = max(game['reached'], r)
            hand_state = dict(round=r, plays=int(hm[5]), action=body.split()[-1] if False else None)
            pa = re.search(r' (play|discard) \[', body)
            hand_state['last_action'] = pa[1] if pa else None
            rnd = r; visit = None; last_obs = None
            continue
        wm = re.match(r'胜利 (\d+)/(\d+)', body)
        if wm:
            won = int(wm[1]); game['reached'] = max(game['reached'], won)
            # plays left after the winning hand: the last logged hand was a play in this round
            left = hand_state.get('plays') if hand_state.get('round') == won else None
            if left is not None and hand_state.get('last_action') == 'play':
                left -= 1
            events.append(dict(game=game['game'], line=ln, time=t, kind='win', round=won, plays_left=left))
            visit = None; last_obs = None; between = []
            continue
        sm = re.match(r'商店 (\S+) (\[.*?\]) (\[.*\])\s*$', body)
        if sm:
            money = int(sm[1]) if sm[1].isdigit() else None
            try:
                tokens = ast.literal_eval(sm[2])
            except (ValueError, SyntaxError):
                tokens = []
            items = parse_items(tokens)
            shop_round = won if won is not None else rnd
            if visit is None:
                visit = dict(id=f"{game['game']}-{shop_round}", n=0)
                kind = 'first'
            else:
                prev = multiset(last_obs['items']); cur = multiset(items)
                bought = [e for e in between if e[0] == 'buy']
                restart = any(e[0] == 'restart' for e in between)
                dm = (last_obs['money'] - money) if money is not None and last_obs['money'] is not None else None
                if cur == prev:
                    kind = 'dup_after_restart' if restart else 'dup'
                elif not (cur - prev):  # subset
                    kind = 'after_buy' if bought or (dm and dm > 0) else 'subset'
                elif dm is not None and 3 <= dm <= 9 and not bought:
                    kind = 'reroll'
                elif dm is None and not bought:
                    kind = 'reroll?'
                else:
                    kind = 'changed'
            kept = ''
            if kind in ('reroll', 'reroll?', 'changed'):
                kept = '|'.join(sorted((multiset(items) & multiset(last_obs['items'])).elements()))
            row = dict(game=game['game'], day=game['day'], line=ln, time=t, visit=visit['id'], seq=visit['n'],
                       round_won=shop_round, total=game['total'], money=money, kind=kind,
                       prev_money=last_obs['money'] if last_obs else None,
                       n_items=len(items), items='|'.join(i['name'] for i in items),
                       kinds='|'.join(i['kind'][0] for i in items),
                       rarity='|'.join(i['rarity'] or '' for i in items),
                       kept_from_prev=kept, raw=scrub('|'.join(tokens)),
                       format='list')
            obs.append(row); visit['n'] += 1; last_obs = dict(items=items, money=money); between = []
            continue
        if re.match(r'商店 ', body):  # oldest format: whole screen text joined by |
            obs.append(dict(game=game['game'], day=game['day'], line=ln, time=t, visit='', seq='', round_won=won,
                            total=game['total'], money=None, kind='fulltext_old', n_items='', items='', kinds='',
                            rarity='', kept_from_prev='', raw=scrub(body)[:600], format='fulltext', prev_money=None))
            continue
        bm = re.match(r'(买入|补记买入) (\S+) (\d+) (\S+)', body)
        if bm:
            ed = '+'.join(e for e, key in (('恐惧', "'blue'"), ('狡猾', "'red'"), ('愉悦', "'joy'")) if key in body)
            after = int(bm[4]) if bm[4].isdigit() else None
            before = last_obs['money'] if last_obs else None
            if buys and buys[-1]['source'] == '视为买入' and buys[-1]['name'] == bm[2] and buys[-1]['line'] == prev_ln:
                buys[-1]['edition'] = ed if '{' in body else ''  # bookkeeping line of an unverified purchase
                continue
            buys.append(dict(game=game['game'], line=ln, time=t, round_won=won, name=bm[2], read_price=int(bm[3]),
                             before=before, after=after,
                             verified_price=(before - after) if before is not None and after is not None else None,
                             source=bm[1], is_lager=bm[2] in LAGERS, edition=ed if '{' in body else ''))
            between.append(('buy', bm[2]))
            if last_obs is not None and after is not None:
                last_obs['money'] = after
            continue
        vm = re.match(r'钱读不到，商品已消失，视为买入 (\S+)', body)
        if vm:
            buys.append(dict(game=game['game'], line=ln, time=t, round_won=won, name=vm[1], read_price=None,
                             before=last_obs['money'] if last_obs else None, after=None, verified_price=None,
                             source='视为买入', is_lager=vm[1] in LAGERS, edition=''))
            between.append(('buy', vm[1])); continue
        tm = re.match(r'交易待核实 (\d+) (\S+) (\d+) (\S+)', body)
        if tm:
            before = int(tm[1]); after = int(tm[4]) if tm[4].isdigit() else None
            buys.append(dict(game=game['game'], line=ln, time=t, round_won=won, name=tm[2], read_price=int(tm[3]),
                             before=before, after=after,
                             verified_price=(before - after) if after is not None else None,
                             source='交易待核实', is_lager=tm[2] in LAGERS, edition=''))
            between.append(('buy', tm[2]))
            if last_obs is not None and after is not None:
                last_obs['money'] = after
            continue
        if body.startswith(('自动推关开始', '出错，重试', '异常，重试', '停止', 'STOP')):
            between.append(('restart', body[:20]))
            if body.startswith('停止，结算'):
                game['end_text'] = scrub(body)[:200]
                if '竞秘成功' in body or '竞秘威功' in body or '回合14/14' in body or '回合12/12' in body:
                    game['outcome'] = 'won' if '失败' not in body else 'lost'
                if '竞秘失败' in body:
                    game['outcome'] = 'lost'
                    mm = re.search(r'红藤深处(\d+)/(\d+)', body)
                    if mm: game['reached'] = int(mm[1])
            continue
        if body.startswith('通关'):
            game['outcome'] = 'won'
    for g in games:
        for k in ('plays', 'discs', 'hand'):
            g[k] = g[k].most_common(1)[0][0] if g[k] else None
    return games, obs, buys, events


def income_rows(obs, events, buys):
    """Money on entering shop r+1 minus money on leaving shop r. Leaving money = last observed balance of the visit
    after applying verified purchases logged after the last scan."""
    rows = []
    by_visit = {}
    for o in obs:
        if o['format'] == 'list':
            by_visit.setdefault(o['visit'], []).append(o)
    wins = {(e['game'], e['round']): e for e in events if e['kind'] == 'win'}
    for vid, seq in by_visit.items():
        g, r = map(int, vid.split('-')) if vid.split('-')[1].isdigit() else (None, None)
        if g is None:
            continue
        nxt = by_visit.get(f'{g}-{r + 1}')
        if not nxt:
            continue
        leave = None
        # last balance: last scan money, then any verified buy after it in the same visit
        last = seq[-1]
        leave = last['money']
        later = [b for b in buys if b['game'] == g and b['line'] > last['line'] and b['line'] < nxt[0]['line']]
        for b in later:
            if b['after'] is not None:
                leave = b['after']
            elif leave is not None:
                leave = None  # unverified purchase: unknown balance
        enter = nxt[0]['money']
        w = wins.get((g, r + 1))
        if leave is None or enter is None or w is None:
            continue
        rows.append(dict(game=g, round_won=r + 1, leave_money=leave, enter_money=enter, gain=enter - leave,
                         plays_left=w['plays_left'], interest_guess=min(5, leave // 5)))
    return rows


def write(name, rows, fields=None):
    if not rows:
        return
    fields = fields or list(rows[0].keys())
    with open(os.path.join(DATA, name), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fields, extrasaction='ignore'); w.writeheader(); w.writerows(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--log', default='C:/Users/huz/Documents/SilverPalace-Auto/auto.log')
    a = p.parse_args()
    os.makedirs(DATA, exist_ok=True)
    games, obs, buys, events = parse(a.log)
    for o in obs:
        g = games[o['game']]
        o['era'] = 'v6' if ('V6' in g['label'] or '实测' in g['label'] or o['line'] >= 942) else 'old'
        o['plays'] = g['plays']; o['hand'] = g['hand']; o['label'] = g['label']
    screens = [o for o in obs if o['kind'] in ('first', 'reroll', 'reroll?')]
    write('shop_observations.csv', obs, ['game', 'day', 'label', 'era', 'plays', 'hand', 'line', 'time', 'visit', 'seq',
                                         'round_won', 'total', 'money', 'prev_money', 'kind', 'n_items', 'items',
                                         'kinds', 'rarity', 'kept_from_prev', 'raw', 'format'])
    write('shop_screens.csv', screens, ['game', 'label', 'era', 'plays', 'hand', 'line', 'time', 'visit', 'round_won',
                                        'total', 'money', 'prev_money', 'kind', 'n_items', 'items', 'kinds', 'rarity',
                                        'kept_from_prev'])
    write('purchases.csv', buys)
    write('income.csv', income_rows(obs, events, buys))
    write('games.csv', [{k: v for k, v in g.items()} for g in games])
    kinds = Counter(o['kind'] for o in obs)
    print('games', len(games), 'shop lines', len(obs), dict(kinds), 'purchases', len(buys))


if __name__ == '__main__':
    main()
