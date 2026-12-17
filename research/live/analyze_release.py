"""Summarise live B vs E_s runs (research/live/release_runs/*.jsonl) into per-run rows, the comparison table and
mechanism checks against the simulator's assumptions. Only screen-read values count as truth.
  python analyze_release.py [--runs id1 id2 ...] [--csv out.csv]
"""
import argparse, csv, glob, json, math, os, re, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = ('双射之冠', '饱和集')
OCR_WORDS = ('手牌识别', '目标复读', '价格不一致', '价格未识别', '知情者数量不符', '补记', '我方分数未确认', '钱读不到',
             '知情者按屏幕修正', '手牌不确定', '目标分未确认', '回合未识别', '更换按钮未识别', '购买前核对失败')
SEL_WORDS = ('选中不符', '选牌后牌面', '选牌异常', '已选牌', '手牌变化', '选牌指令异常')
OP_WORDS = ('交易待核实', '更换未确认', '出售结果未确认', '出售取消', '等一下再点', '弹窗未关闭', '鼠标', '前台')


def rnum(r): return int(str(r).split('/')[0]) if r else None


def load(path):
    return [json.loads(l) for l in open(path, encoding='utf8')]


def wilson(k, n, z=1.96):
    if not n: return (0, 0)
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n); h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)


def summarise(rows):
    start = next((r for r in rows if r['event'] == 'run_start'), {})
    end = [r for r in rows if r['event'] == 'run_end']
    end = end[-1] if end else {}
    arm = start.get('arm') or rows[0].get('arm')
    hands = [r for r in rows if r['event'] == 'hand']
    logs = [r['msg'] for r in rows if r['event'] == 'log']
    reached = max([rnum(h['round']) for h in hands] or [0])
    res = end.get('result', 'unknown')
    # rounds
    rounds = defaultdict(dict)
    for h in hands:
        rd = rounds[rnum(h['round'])]
        rd.setdefault('target', h['target']); rd.setdefault('money_start', h['money_round'])
        rd.setdefault('hand_size', len(h['cards'])); rd.setdefault('knowers', [k['name'] for k in h['knowers']])
        rd['plays'] = rd.get('plays', 0) + (h['action'] == 'play'); rd['discards'] = rd.get('discards', 0) + (h['action'] == 'discard')
        rd['last'] = h
    for r in rows:
        m = re.match(r'胜利 (\d+)/\d+', r.get('msg', '')) if r['event'] == 'log' else None
        if m: rounds[int(m[1])]['won'] = True
        if r['event'] == 'victory' and r.get('round'):
            rd = rounds[rnum(r['round'])]; rd['won'] = True
            rd.update(win_bonus=r.get('win_bonus'), plays_bonus=r.get('plays_bonus'), interest=r.get('interest'))
    # final score of the losing round: target - need after last play is unknown unless the settlement shows it
    buys = [r for r in rows if r['event'] == 'buy']
    knower_buys = [b for b in buys if b['item']['name'] not in LAGER_NAMES]
    b_buys = [m for m in logs if m.startswith('买入')]
    sells = [r for r in rows if r['event'] == 'sell_result' and r.get('sold')]
    rerolls = [r for r in rows if r['event'] == 'reroll'] if arm == 'E_s' else \
        [r for r in rows if r['event'] == 'click' and r.get('click') == 'reroll']
    first_core = {}
    for h in hands:
        for k in h['knowers']:
            if k['name'] in CORE and k['name'] not in first_core:
                first_core[k['name']] = rnum(h['round'])
    # last play pass: a won round whose final action was the play with plays_left == 1
    last_play_pass = sum(1 for n, rd in rounds.items() if rd.get('won') and rd['last']['action'] == 'play'
                         and rd['last']['plays_left'] == 1)
    if res == 'win' and reached in rounds and rounds[reached]['last']['plays_left'] == 1 and rounds[reached]['last']['action'] == 'play':
        last_play_pass += 1                                  # final round: victory screen replaces the 胜利 log
    dev = [(h['round'], h['prev_pred'], h['prev_actual']) for h in hands
           if h.get('prev_actual') is not None and h.get('prev_pred') is not None and h['prev_actual'] != h['prev_pred']]
    ok_pred = sum(1 for h in hands if h.get('prev_actual') is not None and h.get('prev_pred') == h['prev_actual'])
    count = lambda words: sum(1 for m in logs if any(w in m for w in words))
    events = Counter(r['event'] for r in rows)
    first_t = rows[0]['ts']; last_t = rows[-1]['ts']
    lost_round = reached if res == 'loss' else None
    gap = None
    if res == 'loss':
        lh = rounds[reached]['last']
        gap = dict(target=lh['target'], score_before_last=lh['score_now'], last_pred=lh['pred_score'],
                   est_short=lh['need'] - (lh['pred_score'] or 0) if lh['action'] == 'play' else None)
    return dict(run_id=start.get('run_id') or rows[0]['run_id'], arm=arm, result=res, reached=reached,
                lost_round=lost_round, secs=end.get('secs'), start=first_t, end=last_t, note=start.get('note', ''),
                code=start.get('code'), resumed=events['resume'],
                knower_buys=(len(knower_buys) if arm == 'E_s' else sum(1 for m in b_buys if not m.endswith('None'))),
                lager_buys=(len(buys) - len(knower_buys) if arm == 'E_s' else sum(1 for m in b_buys if m.endswith('None'))),
                sells=len(sells), rerolls=len(rerolls), first_core=first_core,
                last_play_pass=last_play_pass, ocr=count(OCR_WORDS) + events['popup_retry'] + events['collector_error'],
                sel=count(SEL_WORDS), op=count(OP_WORDS) + events['runner_exception'] + events['retry_after_error'],
                pred_dev=len(dev), pred_ok=ok_pred, dev_list=dev, gap=gap, rounds=dict(rounds),
                final=[k['name'] + ('*' if k.get('fated') else '') for k in end.get('knowers', [])],
                levels=end.get('levels'), stats=end.get('stats'))


LAGER_NAMES = {'孤独拉格', '完美拉格', '四彩拉格', '琥珀拉格', '双料拉格', '同心拉格', '五月拉格', '三花拉格', '烟熏拉格'}


def mechanisms(all_rows):
    """Screen-truth checks: income, sell refunds, reroll costs, shop prices/editions/宿命."""
    out = defaultdict(list)
    for rows in all_rows:
        arm = rows[0].get('arm')
        hands = [r for r in rows if r['event'] == 'hand']
        start_money = {}
        for h in hands:
            start_money.setdefault(rnum(h['round']), (h['money_round'], h))
        shop_first = {}
        for r in rows:
            if r['event'] == 'shop_screen' and r.get('money') is not None:
                shop_first.setdefault(rnum(r['round']), r['money'])
        wins = {rnum(r['round']): r for r in rows if r['event'] == 'victory' and r.get('round')}
        for r in rows:                     # runs recorded before the on_log fix: victory only in the log line
            m = re.match(r'胜利 (\d+)/\d+', r.get('msg', '')) if r['event'] == 'log' else None
            if m: wins.setdefault(int(m[1]), {})
        last_hand = {}
        for h in hands: last_hand[rnum(h['round'])] = h
        for n, v in wins.items():
            m0 = start_money.get(n, (None,))[0]; m1 = shop_first.get(n)
            lh = last_hand.get(n)
            if m0 is None or m1 is None or lh is None: continue
            # plays left at victory = plays_left at the last hand - 1 (that hand was the winning play)
            pl = lh['plays_left'] - 1 if lh['action'] == 'play' else None
            dl = lh['discards_left']
            pred = 3 + (pl or 0) + min(5, m0 // 5)
            out['income'].append(dict(run=rows[0]['run_id'], arm=arm, round=n, money_start=m0, shop_money=m1,
                                      observed=m1 - m0, model=pred, plays_left=pl, discards_left=dl,
                                      screen=(v.get('win_bonus'), v.get('plays_bonus'), v.get('interest'))))
        for r in rows:
            if r['event'] == 'sell_result':
                out['sell'].append(dict(run=rows[0]['run_id'], knower=r['knower']['name'], paid=r['knower'].get('paid'),
                                        editions={k: r['knower'][k] for k in ('red', 'blue', 'joy') if k in r['knower']},
                                        fated=r['knower'].get('fated'), shown=r.get('shown_refund'),
                                        observed=r.get('refund'), model=r.get('expected_refund'), sold=r.get('sold')))
            if r['event'] == 'reroll':
                out['reroll'].append((r.get('cost_model'), r.get('cost_actual')))
            if r['event'] == 'shop_screen':
                for q in r.get('slots_parsed', []):
                    if q.get('name') and q.get('price') is not None:
                        out['offers'].append(dict(arm=arm, round=rnum(r['round']), name=q['name'], price=q['price'],
                                                  fated=q.get('fated'), editions=q.get('editions'), kind=q.get('kind'),
                                                  rarity=q.get('rarity'), screen=(rows[0]['run_id'], r['seq'])))
            if r['event'] in ('sell_popup', 'knower_inspect'):
                out['popups'].append(dict(knower=r['knower']['name'], fated=r['knower'].get('fated'),
                                          sell_word=r.get('sell_word', None), fated_text=r.get('fated_text')))
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--runs', nargs='*'); ap.add_argument('--csv')
    ap.add_argument('--json')
    a = ap.parse_args()
    files = sorted(glob.glob(os.path.join(HERE, 'release_runs', '*.jsonl')))
    if a.runs: files = [f for f in files if any(x in f for x in a.runs)]
    all_rows = [load(f) for f in files]
    S = [summarise(r) for r in all_rows]
    for s in S:
        print(s['run_id'], s['arm'], s['result'], 'reached', s['reached'], 'secs', s['secs'], 'kbuys', s['knower_buys'],
              'lagers', s['lager_buys'], 'sells', s['sells'], 'rerolls', s['rerolls'], 'core', s['first_core'],
              'lastplay', s['last_play_pass'], 'ocr', s['ocr'], 'sel', s['sel'], 'op', s['op'],
              'pred ok/dev', s['pred_ok'], s['pred_dev'], 'gap', s['gap'], 'final', s['final'])
    print()
    for arm in ('B', 'E_s'):
        G = [s for s in S if s['arm'] == arm]
        if not G: continue
        n = len(G); w = sum(s['result'] == 'win' for s in G)
        lo, hi = wilson(w, n)
        bucket = Counter('4-6' if s['lost_round'] and 4 <= s['lost_round'] <= 6 else '7-11' if s['lost_round'] and 7 <= s['lost_round'] <= 11
                         else '12-14' if s['lost_round'] and s['lost_round'] >= 12 else '1-3' if s['lost_round'] else 'win' for s in G)
        cores = [min(s['first_core'].values()) for s in G if s['first_core']]
        print(f"{arm}: n={n} wins={w} rate={w/n:.0%} wilson95=[{lo:.0%},{hi:.0%}] reached={sum(s['reached'] for s in G)/n:.1f}"
              f" mins={sum((s['secs'] or 0) for s in G)/n/60:.1f} buckets={dict(bucket)}"
              f" kbuys={sum(s['knower_buys'] for s in G)/n:.1f} sells={sum(s['sells'] for s in G)/n:.1f}"
              f" rerolls={sum(s['rerolls'] for s in G)/n:.1f} core_first={sum(cores)/len(cores) if cores else None} (in {len(cores)}/{n})"
              f" wins_without_core={sum(1 for s in G if s['result']=='win' and not s['first_core'])}"
              f" lastplay={sum(s['last_play_pass'] for s in G)} ocr={sum(s['ocr'] for s in G)} sel={sum(s['sel'] for s in G)}"
              f" op={sum(s['op'] for s in G)} pred_dev={sum(s['pred_dev'] for s in G)}/{sum(s['pred_dev']+s['pred_ok'] for s in G)}")
    M = mechanisms(all_rows)
    print('\nincome checks (observed shop money - round start money vs 3 + plays left + min(5, money//5))')
    bad = [x for x in M['income'] if x['observed'] != x['model']]
    print(' total', len(M['income']), 'mismatch', len(bad))
    for x in bad[:20]: print('  ', x)
    print('sell checks', M['sell'])
    print('reroll (model, actual)', Counter(map(tuple, M['reroll'])))
    offers = M['offers']
    seen = {}
    for o in offers: seen[(o['screen'], o['name'])] = o
    ks = [o for o in seen.values() if o['kind'] == 'knower' or (o['name'] not in LAGER_NAMES and o['rarity'])]
    print('distinct knower offers', len(ks), 'fated', sum(o['fated'] for o in ks), 'editions', Counter(e for o in ks for e in o['editions']))
    names_f = defaultdict(set)
    for o in ks: names_f[o['name']].add(bool(o['fated']))
    print('names seen both fated and not:', sorted(n for n, v in names_f.items() if len(v) == 2))
    print('popups', Counter((p['fated'], p['sell_word'], p['fated_text']) for p in M['popups']))
    if a.json:
        json.dump(dict(runs=S, mech=M), open(a.json, 'w', encoding='utf8'), ensure_ascii=False, default=str, indent=1)
    if a.csv:
        with open(a.csv, 'w', newline='', encoding='utf-8-sig') as f:
            keys = [k for k in S[0] if k not in ('rounds', 'dev_list')]
            w = csv.DictWriter(f, keys); w.writeheader()
            for s in S: w.writerow({k: json.dumps(s[k], ensure_ascii=False) if isinstance(s[k], (dict, list)) else s[k] for k in keys})


if __name__ == '__main__':
    main()
