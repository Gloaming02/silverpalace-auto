"""Live data collector (research only). Wraps the installed pilot without modifying it.

Usage (from any folder, game open at 1920x1080, elevated clicker running):
    python collect.py --runs 10 --char 阿芙 --rounds 14
Every run gets a unique run_id; events go to runs/<run_id>.jsonl and masked
JPEG frames of shop / victory / settlement screens to shots/<run_id>/.

Strategy = Codex's live_full setup (MC play planner + premium/extra shop rows), the
same one that cleared 阿芙 III live on 2026-12-16; the collector only observes.
No reward claims, no refills, no sells. F8 or card.stop stops everything.
"""
import json, os, re, sys, time, uuid, shutil, argparse, traceback
from pathlib import Path

DESK = Path.home() / 'Documents/SilverPalace-Auto'
CODEX = Path('C:/Users/huz/.codex/worktrees/offline-eval/silverpalace-auto')
WORK = Path.home() / 'Documents/Codex/2026-12-16/https-space-bilibili-com-478355979-image/work'
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))            # research/ (names.py)
sys.path.insert(0, str(WORK))                   # live_premium.py
import live_premium as lp                       # chdir(DESK), codex strategy, pilot.plan, market.offers=premium
import pilot, look, game, auto, market, advise, campaign
import evaluate_extra, shop_policy, simulate
import evaluate_mc as mc
from names import LAGERS, SEALS, norm

SLOTS = [(857, 476), (1397, 476), (857, 698), (1397, 698)]
REROLL, NEXT = (748, 967), (1203, 967)
RARITY = {'普通', '罕见', '稀有', '史诗', '传说', '至高'}

# ---------------------------------------------------------------- privacy
ID_RE = re.compile(r'\d{8,}')
UIDISH = re.compile(r'(?i)^[^\u4e00-\u9fff]{0,3}[\u4e00-\u9fffA-Za-z丨|]{0,2}\s*[丨|lI1]?\s*D\s*[:：]')

def mask(s):
    s = ID_RE.sub('<id>', str(s))
    return re.sub(r'(?i)UID\s*[:：]?\s*\S+', 'UID:****', s)

def private(line):
    t = line['t']
    return bool(ID_RE.search(t)) or 'UID' in t.upper() or bool(UIDISH.match(t)) or (line['cx'] < 420 and line['cy'] > 1035)

_look = look.look
LAST = dict(ls=None, t=0, shot=None, money=None, money_t=0)

def safe_look(region=None):
    lines, box = _look(region)
    lines = [dict(l, t=mask(l['t'])) for l in lines if not private(l)]  # masked before anything touches disk
    if region is None:
        LAST.update(ls=lines, t=time.time())
    return lines, box
look.look = safe_look

_log = pilot.log
def safe_log(*a):
    _log(*(mask(x) for x in a))
    try: on_log(' '.join(map(str, a)))
    except Exception: rec('collector_error', where='on_log', err=traceback.format_exc()[-400:])
pilot.log = safe_log
campaign.log = safe_log

_money = game.money
def money_hook():
    m = _money(); LAST.update(money=m, money_t=time.time()); return m
game.money = money_hook

# ---------------------------------------------------------------- run state / output
RUN = dict(id=None, file=None, shots=None, seq=0, char=None, diff=None, rounds=None,
           shop_round=None, shop_n=0, last_sig=None, clicks_since=[], screens=0)

def rec(kind, **kw):
    if not RUN['file']: return
    RUN['seq'] += 1
    row = dict(run_id=RUN['id'], seq=RUN['seq'], ts=time.strftime('%Y-%m-%d %H:%M:%S'), event=kind, **kw)
    with open(RUN['file'], 'a', encoding='utf8') as f:
        f.write(json.dumps(row, ensure_ascii=False) + '\n')  # OCR text is masked in safe_look/safe_log

def save_shot(tag):
    """Masked JPEG of the frame that produced LAST['ls'] (bottom-left id corner blacked out)."""
    try:
        from PIL import Image, ImageDraw
        im = Image.open(look.SHOT).convert('RGB')
        if im.size != (1920, 1080): return None
        d = ImageDraw.Draw(im); d.rectangle((0, 1030, 430, 1080), fill=0)
        name = f"{RUN['seq']:05d}_{tag}.jpg"
        im.save(RUN['shots'] / name, quality=82)
        return name
    except Exception:
        return None

def state_view(st):
    return dict(round=st.get('cur_round'), knowers=[{k: v for k, v in kn.items()} for kn in st.get('knowers', [])],
                levels=st.get('levels', {}), seals=st.get('seals', []), slots=st.get('slots'),
                owned=st.get('owned', []), played=st.get('played', {}))

# ---------------------------------------------------------------- shop parsing
EDITION = {'恐惧': r'恐惧[：:]\s*传闻', '狡猾': r'狡猾[：:]\s*可信', '愉悦': r'[愉怵]悦[：:]\s*可信'}

def local_price(x, y):
    """auto.price() on the frame that produced the OCR lines (auto.price reads game.SHOT)."""
    from PIL import Image, ImageOps
    path = os.path.join(os.environ.get('TEMP', '.'), 'sp_collect_price.png')
    with Image.open(look.SHOT) as frame:
        roi = frame.crop((x - 36, y - 12, x - 5, y + 12))
    gray = ImageOps.autocontrast(roi.convert('L'))
    gray.resize((gray.width * 5, gray.height * 5), Image.Resampling.LANCZOS).save(path)
    lines = look.ocr(path, 'en-US')
    if len(lines) == 1 and re.fullmatch(r'[1-9]|1[0-9]|2[0-5]', lines[0]['t'].strip()):
        return int(lines[0]['t'].strip())
    return None

def parse_slot(ls, x, y):
    box = [l for l in ls if x - 340 < l['cx'] < x + 95 and y - 205 < l['cy'] < y + 25]
    title = [l for l in ls if abs(l['cx'] - (x - 211)) <= 55 and abs(l['cy'] - (y - 167)) <= 12]
    row = [l for l in ls if abs(l['cy'] - (y - 167)) <= 14 and x - 300 < l['cx'] < x + 95]
    desc_l = [l for l in ls if x - 294 < l['cx'] < x + 80 and y - 150 < l['cy'] < y - 42]
    desc = ''.join(l['t'].replace(' ', '') for l in desc_l)
    raw_name = re.sub('[^一-鿿]', '', title[0]['t']) if len(title) == 1 else None
    kind, name = norm(raw_name) if raw_name else (None, None)
    rarity = [l['t'].strip() for l in row if l['t'].strip() in RARITY or norm(l['t'].strip())[0] == 'rarity']
    empty = any('暂无道具' in l['t'] for l in box)
    if name in LAGERS: kind = 'lager'
    elif name in SEALS: kind = 'seal'
    elif rarity or kind == 'knower': kind = 'knower'
    eds = [k for k, p in EDITION.items() if re.search(p, desc)]
    loose = [w for w in ('恐惧', '狡猾', '愉悦', '怵悦', '宿命') if w in desc]
    full = pilot.displayed_price(ls, x, y)
    try: crop = local_price(x, y)
    except Exception: crop = None
    return dict(x=x, y=y, empty=empty, raw_title=[l['t'] for l in title], name=name, kind=kind,
                rarity=(norm(rarity[0])[1] if rarity else None), desc=desc,
                editions=eds, edition_words=loose, fated=('宿命' in desc or '无法卖出' in desc),
                price_full=full, price_crop=crop,
                lines=[[l['t'], l['cx'], l['cy']] for l in box])

def classify_screen():
    """What happened since the previous shop screen of this shop visit."""
    kinds = [c[0] for c in RUN['clicks_since']]
    if RUN['shop_n'] == 0: return 'first'
    if 'buy' in kinds and 'reroll' in kinds: return 'mixed'
    if 'buy' in kinds: return 'after_buy'
    if 'reroll' in kinds: return 'reroll'
    return 'rescan'

def record_shop(st, ls, rows):
    rnd = st.get('cur_round')
    if RUN['shop_round'] != rnd:
        RUN.update(shop_round=rnd, shop_n=0, last_sig=None, clicks_since=[])
    sig = tuple((l['t'], l['cx'] // 8, l['cy'] // 8) for l in ls if l['cy'] < 760)
    etype = classify_screen()
    dup = sig == RUN['last_sig'] and not RUN['clicks_since']
    t = pilot.text(ls)
    count = re.search('知情者([0-9])/([0-9])', t)
    seals = re.search(r'火漆印章([0-9])/([0-9])', t)
    reroll_lines = [[l['t'], l['cx'], l['cy']] for l in ls if abs(l['cx'] - 748) < 90 and abs(l['cy'] - 967) < 30]
    money = LAST['money'] if time.time() - LAST['money_t'] < 6 else None
    slots = [parse_slot(ls, x, y) for x, y in SLOTS]
    shot = None if dup else save_shot('shop')
    rec('shop_screen', round=rnd, visit_screen=RUN['shop_n'], screen_type=etype, duplicate=dup,
        clicks=RUN['clicks_since'], money=money,
        knower_count=(count.groups() if count else None), seal_inv=(seals.groups() if seals else None),
        reroll_lines=reroll_lines, slots=slots, offers=[[r[0], r[1], r[2], r[3]] for r in rows],
        state=state_view(st), shot=shot,
        ocr=[[l['t'], l['cx'], l['cy']] for l in ls])
    RUN['screens'] += 1
    if not dup: RUN['shop_n'] += 1
    RUN['last_sig'] = sig; RUN['clicks_since'] = []

_offers = market.offers          # live_full's full() is installed below; record around it
def recording_offers(st, ls, **kw):
    rows = _offers(st, ls, **kw)
    if not kw and RUN['file']:
        try: record_shop(st, ls, rows)
        except Exception: rec('collector_error', where='shop', err=traceback.format_exc()[-600:])
    return rows

# ---------------------------------------------------------------- clicks / plays / logs
_click = pilot.click
def click_hook(x, y, delay=.7):
    kind = ('buy' if (x, y) in SLOTS else 'reroll' if (x, y) == REROLL else 'next' if (x, y) == NEXT else 'other')
    m = LAST['money'] if time.time() - LAST['money_t'] < 8 else None
    RUN['clicks_since'].append([kind, x, y, m])
    if kind in ('buy', 'reroll', 'next'): rec('click', click=kind, x=x, y=y, money_before=m, round=RUN['shop_round'])
    return _click(x, y, delay)
pilot.click = click_hook

_plan = pilot.plan
def plan_hook(cards, st, need):
    target = st.get('verified_target'); me = (target - need) if target is not None else None
    action, idx, best = _plan(cards, st, need)
    rec('hand', round=st.get('cur_round'), plays_left=st.get('plays'), discards_left=st.get('disc'),
        cards=cards, target=target, score_now=me, pred_total_before=st.get('pred', 0), need=need,
        action=action, idx=idx, hand_type=best.get('牌型'), pred_score=best.get('分数'),
        scoring=best.get('计分牌'), last_play=st.get('last_play'),
        knowers=[k.get('name') for k in st.get('knowers', [])], levels=st.get('levels', {}))
    return action, idx, best
pilot.plan = plan_hook

def numbers_near(ls, word):
    a = next((l for l in ls if word in l['t']), None)
    if not a: return None
    vals = [l for l in ls if re.fullmatch(r'\+?\d{1,3}', l['t'].strip()) and abs(l['cy'] - a['cy']) < 25 and l['cx'] > a['cx']]
    return int(vals[0]['t'].strip('+')) if vals else None

def on_log(msg):
    if not RUN['file']: return
    rec('log', msg=msg[:400])
    if msg.startswith('胜利'):
        ls = LAST['ls'] or []
        rec('victory', round=msg.split()[-1] if len(msg.split()) > 1 else None, shot=save_shot('victory'),
            win_bonus=numbers_near(ls, '胜利奖励'), plays_bonus=numbers_near(ls, '剩余出牌'),
            interest=numbers_near(ls, '额外线索'), ocr=[[l['t'], l['cx'], l['cy']] for l in ls])
    elif msg.startswith('停止，结算') or msg.startswith('停止'):
        ls = LAST['ls'] or []
        rec('stop', msg=msg[:300], shot=save_shot('end'), ocr=[[l['t'], l['cx'], l['cy']] for l in ls])

# ---------------------------------------------------------------- live_full strategy (copied, not imported: live_full runs on import)
original, premium, stats = lp.original, lp.premium, lp.stats
def full(st, ls, **kwargs):
    rows = premium(st, ls, **kwargs)
    if kwargs or len(st['knowers']) >= 2: return rows
    rnd = int(st.get('cur_round', '99/14').split('/')[0])
    if not 1 <= rnd <= 3: return rows
    ext = original(st, ls, weights=evaluate_extra.EXTRA)
    if not ext: return rows
    money = game.money()
    if money is None: return rows
    shop = [None] * 4
    for w, n, x, y, r in ext:
        if r and n not in {q[1] for q in rows}:
            price = pilot.displayed_price(ls, x, y) or auto.price((x, y))
            desc = ''.join(l['t'] for l in ls if x - 294 < l['cx'] < x + 80 and y - 150 < l['cy'] < y - 42)
            shop[simulate.SLOTS.index((x, y))] = dict(name=n, price=price, desc=desc)
    if not any(shop): return rows
    result = shop_policy.choose(dict(st, offline_eval=True), shop, money, rnd, mc.TARGETS,
                                8 + int('特权' in st.get('owned', [])), evaluate_extra.EXTRA)
    if result:
        i, r = result
        rows.append((evaluate_extra.EXTRA[r['name']], r['name'], *simulate.SLOTS[i], r))
    return rows
_offers = full
market.offers = recording_offers

# ---------------------------------------------------------------- menu flow between runs
def page():
    ls = look.look()[0]; return ls, pilot.text(ls)

def btn(ls, name): return next((l for l in ls if l['t'].replace(' ', '') == name), None)

def wait_for(pred, tries=15, gap=1.0):
    for _ in range(tries):
        ls, t = page()
        if pred(t): return ls, t
        time.sleep(gap)
    return None, t

def start_run(char, rounds):
    """From character page / level page / round-1 banner to round 1 of a fresh run."""
    for _ in range(10):
        pilot.check()
        ls, t = page()
        if any(w in t for w in ('补充', '行程不足', '购买铁币', '铁币不足')):
            c = btn(ls, '取消')
            if c: pilot.click(c['cx'], c['cy'], 2)
            raise SystemExit('出现补充提示，停止（不补充）')
        if f'回合1/{rounds}' in t and char in t and '回合开始' in t:
            return 'banner'
        if '开始竞秘' in t:
            if '难度Ⅲ' not in t and '难度III' not in t: raise SystemExit('难度不是 III，停止')
            campaign.new_run(); pilot.log('采集 开新局', char, 'III'); pilot.click(1666, 986, 4); continue
        if btn(ls, '挑战') and char in t:
            pilot.click(1680, 950, 3); continue
        if ('出牌' in t or '弃牌' in t) and f'/{rounds}' in t:
            raise SystemExit('已在对局中，不是新局，停止')
        time.sleep(1.5)
    raise SystemExit('没能进入第 1 回合')

def after_run(char, rounds):
    """Settlement -> skip rewards (never claim) -> 重新挑战. Returns 'win'/'loss'."""
    result = None
    for _ in range(25):
        pilot.check()
        ls, t = page()
        if any(w in t for w in ('补充', '行程不足', '购买铁币', '铁币不足')):
            c = btn(ls, '取消')
            if c: pilot.click(c['cx'], c['cy'], 2)
            raise SystemExit('出现补充提示，停止（不补充）')
        if '竞秘失败' in t: result = result or 'loss'
        if '竞秘成功' in t or '红藤尽头' in t and btn(ls, '结算'): result = result or 'win'
        if '红藤尽头' in t and btn(ls, '结算'):
            pilot.click(699, 969, 4); continue
        if '点击空白处继续' in t or '点击任意处继续' in t:
            pilot.click(952, 982, 3); continue
        if '领取奖励' in t:
            skip, retry = btn(ls, '跳过'), btn(ls, '重新挑战')
            if skip: pilot.log('跳过领奖'); pilot.click(skip['cx'], skip['cy'], 4); continue
            if retry:
                result = result or 'loss'
                campaign.new_run(); pilot.log('采集 重新挑战'); pilot.click(retry['cx'], retry['cy'], 5); return result
            raise SystemExit('结算页按钮未确认')
        if btn(ls, '重新挑战') and btn(ls, '退出'):
            b = btn(ls, '重新挑战'); campaign.new_run(); pilot.log('采集 重新挑战')
            pilot.click(b['cx'], b['cy'], 5); return result
        if btn(ls, '挑战') or '开始竞秘' in t:
            return result
        time.sleep(1.2)
    raise SystemExit('结算流程未完成')

def one_run(char, rounds, diff, resume=None):
    rid = resume or time.strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:6]
    base = HERE / 'runs'; base.mkdir(exist_ok=True)
    shots = HERE / 'shots' / rid; shots.mkdir(parents=True, exist_ok=True)
    f = base / f'{rid}.jsonl'
    seq = sum(1 for _ in open(f, encoding='utf8')) if resume else 0
    RUN.update(id=rid, file=f, shots=shots, seq=seq, char=char, diff=diff, rounds=rounds,
               shop_round=None, shop_n=0, last_sig=None, clicks_since=[], screens=0)
    st = advise.load_state()
    if resume: rec('resume', note='collector restarted mid-run; next shop screen of this round is tagged first again', state=state_view(st))
    else: rec('run_start', char=char, difficulty=diff, rounds=rounds, strategy='codex live_full (MC + premium + early extra), no sell',
        collector='research/live/collect.py v1', max_plays=st.get('max_plays'), max_disc=st.get('max_disc'),
        slots=st.get('slots'), state=state_view(st))
    err = None
    for attempt in range(40):
        err = None
        try: pilot.run()
        except SystemExit as e: err = str(e); pilot.log('停止', e)
        if err and any(k in err for k in ('鼠标', '前台', '失焦')):   # user touched the mouse: wait, then go on
            rec('pause', reason=err[:120]); time.sleep(3); continue
        break
    st = advise.load_state()
    ls, t = page()
    m = re.search(r'红藤深处(\d+)/(\d+)', t) or re.search(r'回合(\d+)/(\d+)', t)
    won = ('竞秘成功' in t or '红藤尽头' in t) and '结算' in t and '失败' not in t
    lost = '竞秘失败' in t
    rec('run_end', result=('win' if won else 'loss' if lost else 'unknown'), last_round=st.get('cur_round'),
        screen_round=(m.groups() if m else None), error=err, final_score=st.get('pred'),
        state=state_view(st), stats=dict(stats), shop_screens=RUN['screens'],
        ocr=[[l['t'], l['cx'], l['cy']] for l in ls], shot=save_shot('final'))
    return rid, ('win' if won else 'loss' if lost else 'unknown'), err

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--runs', type=int, default=1); ap.add_argument('--char', default='阿芙')
    ap.add_argument('--rounds', type=int, default=14); ap.add_argument('--diff', default='III')
    ap.add_argument('--resume', default=None)
    a = ap.parse_args()
    st = advise.load_state()
    done = []
    for i in range(a.runs):
        pilot.check()
        resume = a.resume if i == 0 else None
        if not resume:
            start_run(a.char, a.rounds)
            st = advise.load_state()
            if st.get('max_plays') != 3 or st.get('slots') != 6 or st.get('knowers'):
                raise SystemExit(f'新局状态异常 {st.get("max_plays")} {st.get("slots")} {len(st.get("knowers", []))}')
        rid, res, err = one_run(a.char, a.rounds, a.diff, resume)
        done.append((rid, res))
        print('RUN', i + 1, rid, res, err, flush=True)
        if err and not err.startswith('停止，结算') and res == 'unknown':
            pilot.log('采集停止：对局异常', err); break
        RUN['file'] = None
        if i + 1 < a.runs:
            after_run(a.char, a.rounds)
    print('DONE', done, flush=True)

if __name__ == '__main__':
    try: main()
    except SystemExit as e:
        pilot.log('采集停止', e); print('STOPPED', e, flush=True)
