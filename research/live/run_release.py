"""Live A/B runner for the v1.0.19 pre-release study (research only; installed app untouched).

Arms (frozen, research/results/release_params.json; no re-tuning):
  B    v1.0.18 with 「新策略（测试）」: pilot.ENHANCED=True -> planner.choose + released pilot.shop
       (market.offers -> select_lagers -> affordable, reroll >= 23 coins in the first 3 passes, never sells).
  E_s  release_eval.py arm E_s: value purchases (value_policy, horizon 6, weights 1/.8/.6/.5/.4/.3, reserve 25,
       sell=True) + force-buy 双射之冠/饱和集 (growth_exp force) + remaining-hand planner (leftover.py) on top of
       the released planner. Swaps sell a non-宿命 knower (per instance) and buy the new card.

Game I/O, play execution, selection check and menu flow are the unmodified v1.0.18 modules, run from an isolated
copy (git archive 990d114) at --runtime (own state.json / auto.log / card.stop). Research valuation modules are
loaded under a private namespace so they never shadow the release modules (paths printed at start).

  python run_release.py --check                       # print module paths, verify sources, no game
  python run_release.py --schedule E_s,B,E_s,B --char 阿芙 --rounds 14 --diff III
  python run_release.py --resume <run_id> --arm E_s   # continue a run after an interruption
Stop: F8, or create card.stop in the runtime folder, or `stop_after` file (finish the current run, then stop).
"""
import argparse, importlib, json, os, re, sys, time, traceback, uuid
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent            # research/live
RES = HERE.parent                                 # research
REPO = RES.parent                                 # shop-research worktree root
RUNTIME = Path(os.environ.get('SP_RUNTIME', Path.home() / 'Documents/SilverPalace-Research/v1018'))
CODE_VERSION = "run_release v1.2 (knower pitch 55px + popup-name search; decisions unchanged)"


# ------------------------------------------------------------------ module loading
def load_research():
    """Import the research stack (value_policy, growth_exp, leftover, experiments) with the research advise /
    market / strategy / simulate / evaluate_mc, then restore sys.modules so the release modules keep their names."""
    names = ('advise', 'market', 'strategy', 'score', 'simulate', 'evaluate_mc', 'evaluate_scenarios', 'shop_model',
             'target_guard', 'evaluate_lineup', 'experiments', 'value_policy', 'growth_exp', 'leftover', 'names',
             'evaluate_resale', 'evaluate_extra', 'shop_policy', 'thrift')
    saved = {n: sys.modules.pop(n) for n in list(sys.modules) if n in names}
    path0 = list(sys.path)
    sys.path[:0] = [str(RES), str(REPO)]
    try:
        mods = {n: importlib.import_module(n) for n in ('value_policy', 'growth_exp', 'leftover', 'experiments', 'names')}
        mods['advise'] = sys.modules['advise']; mods['market'] = sys.modules['market']
        mods['evaluate_mc'] = sys.modules['evaluate_mc']
        cfg = mods['experiments'].make_cfg('afu', 'structured')
    finally:
        loaded = {n: sys.modules.pop(n) for n in list(sys.modules) if n in names}
        sys.path[:] = path0
        sys.modules.update(saved)
    mods['_all'] = loaded
    return mods, cfg


os.chdir(RUNTIME)
sys.path.insert(0, str(RUNTIME))
RS, CFG = load_research()
import pilot, campaign, look, game, advise, market, strategy, planner, rollout, auto, capture, privacy  # noqa: E402
REL = dict(advise=advise, strategy=strategy, rollout=rollout, planner=planner)
vp, gx_mod, leftover, names_mod = RS['value_policy'], RS['growth_exp'], RS['leftover'], RS['names']
PARAMS = json.load(open(RES / 'results/release_params.json', encoding='utf8'))


def module_report():
    rows = {k: m.__file__ for k, m in dict(pilot=pilot, campaign=campaign, game=game, look=look, advise=advise,
                                          market=market, strategy=strategy, planner=planner, rollout=rollout).items()}
    rows.update({'research.' + k: m.__file__ for k, m in RS['_all'].items()})
    return rows


def verify_sources():
    """Release decision modules in the runtime == research/v1017_src (the offline B/E_s bot) == v1.0.18."""
    bad = []
    for m in ('advise', 'market', 'strategy', 'score', 'rollout', 'planner'):
        a = (RUNTIME / f'{m}.py').read_bytes().replace(b'\r\n', b'\n')
        b = (RES / 'v1017_src' / f'{m}.py').read_bytes().replace(b'\r\n', b'\n')
        if a != b: bad.append(m)
    commit = (RUNTIME / 'RELEASE_COMMIT').read_text().strip() if (RUNTIME / 'RELEASE_COMMIT').exists() else None
    for m, mod in RS['_all'].items():
        if Path(mod.__file__).resolve().parent not in (RES, REPO):
            bad.append('research.' + m)
    for m in (pilot, planner, advise, market):
        if Path(m.__file__).resolve().parent != RUNTIME.resolve():
            bad.append(m.__name__ + '@' + m.__file__)
    return commit, bad


# ------------------------------------------------------------------ privacy + recording
UIDISH = re.compile(r'(?i)^[^一-鿿]{0,3}[一-鿿A-Za-z丨|]{0,2}\s*[丨|lI1]?\s*D\s*[:：]')
def private(line):
    t = line['t']
    return bool(re.search(r'\d{8,}', t)) or 'UID' in t.upper() or bool(UIDISH.match(t)) or (line['cx'] < 420 and line['cy'] > 1035)

_look = look.look
LAST = dict(ls=None, money=None, money_t=0)
def safe_look(region=None):
    lines, box = _look(region)
    lines = [dict(l, t=privacy.scrub(l['t'])) for l in lines if not private(l)]
    if region is None: LAST['ls'] = lines
    return lines, box
look.look = safe_look

_money = game.money
def money_hook():
    m = _money(); LAST.update(money=m, money_t=time.time()); return m
game.money = money_hook

RUN = dict(id=None, file=None, shots=None, seq=0, arm=None, n_shot=0)
def rec(kind, **kw):
    if not RUN['file']: return
    RUN['seq'] += 1
    row = dict(run_id=RUN['id'], arm=RUN['arm'], seq=RUN['seq'], ts=time.strftime('%Y-%m-%d %H:%M:%S'), event=kind, **kw)
    with open(RUN['file'], 'a', encoding='utf8') as f:
        f.write(json.dumps(row, ensure_ascii=False, default=str) + '\n')

def save_shot(tag, src=None):
    """Masked JPEG (bottom-left id corner blacked out); local only (shots/ is git-ignored)."""
    try:
        from PIL import Image, ImageDraw
        im = Image.open(src or look.SHOT).convert('RGB')
        if im.size != (1920, 1080): return None
        ImageDraw.Draw(im).rectangle((0, 1030, 430, 1080), fill=0)
        name = f"{RUN['seq']:05d}_{tag}.jpg"; im.save(RUN['shots'] / name, quality=80)
        return name
    except Exception:
        return None

def ocr_rows(ls): return [[l['t'], l['cx'], l['cy']] for l in ls]

_log = pilot.log
def safe_log(*a):
    _log(*a)
    msg = privacy.scrub(' '.join(map(str, a)))
    try: on_log(msg)
    except Exception: rec('collector_error', where='on_log', err=traceback.format_exc()[-400:])
pilot.log = safe_log; campaign.log = safe_log

def numbers_near(ls, word):
    a = next((l for l in ls if word in l['t']), None)
    if not a: return None
    vals = [l for l in ls if re.fullmatch(r'\+?\d{1,4}', l['t'].strip()) and abs(l['cy'] - a['cy']) < 25 and l['cx'] > a['cx']]
    return int(vals[0]['t'].strip('+')) if vals else None

def on_log(msg):
    if not RUN['file']: return
    rec('log', msg=msg[:400])
    body = msg                     # pilot.log adds the clock itself; on_log gets the bare message
    if body.startswith('胜利'):
        ls = LAST['ls'] or []
        rec('victory', round=body.split()[-1] if len(body.split()) > 1 else None, shot=save_shot('victory'),
            win_bonus=numbers_near(ls, '胜利奖励'), plays_bonus=numbers_near(ls, '剩余出牌'),
            interest=numbers_near(ls, '额外线索'), ocr=ocr_rows(ls))
    elif body.startswith('停止'):
        ls = LAST['ls'] or []
        rec('stop', msg=body[:300], shot=save_shot('end'), ocr=ocr_rows(ls))


def knower_view(st):
    return [dict(k) for k in st.get('knowers', [])]


# ------------------------------------------------------------------ play decisions
STATS = Counter()
HAND_CTX = dict(prev=None)

def decide(cards, st, need):
    """pilot.hand calls planner.choose(cards, st, need) when ENHANCED. B: released; E_s: + leftover."""
    t0 = time.perf_counter()
    ref = planner.plan(cards, dict(st, enhanced=True), need, STATS)
    out = ref
    if RUN['arm'] == 'E_s':
        out = leftover.plan(REL, cards, st, need, STATS, ref)
    ms = round((time.perf_counter() - t0) * 1000)
    action, idx, best = out
    target = st.get('verified_target'); me = target - need if target is not None else None
    prev = HAND_CTX['prev']
    actual = None
    if prev and prev['round'] == st.get('cur_round') and prev['action'] == 'play' and me is not None:
        actual = me - prev['me']
    rec('hand', round=st.get('cur_round'), plays_left=st.get('plays'), discards_left=st.get('disc'), cards=cards,
        seen=list(st.get('seen', [])), target=target, score_now=me, need=need, money_round=st.get('money'),
        action=action, idx=idx, picked=[cards[i - 1] for i in idx], hand_type=best.get('牌型'),
        pred_score=best.get('分数'), scoring=best.get('计分牌'), last_play=st.get('last_play'),
        ref=[ref[0], ref[1]], leftover_switch=(out is not ref), dec_ms=ms,
        prev_pred=(prev or {}).get('pred'), prev_actual=actual,
        knowers=knower_view(st), levels=st.get('levels', {}), unsure=st.get('unsure', 0))
    HAND_CTX['prev'] = dict(round=st.get('cur_round'), action=action, me=me, pred=best.get('分数'))
    return out

planner.choose = decide


# ------------------------------------------------------------------ shop helpers
SLOTS = [(857, 476), (1397, 476), (857, 698), (1397, 698)]
REROLL, NEXT = (748, 967), (1203, 967)
RARITY = {'普通', '罕见', '稀有', '史诗', '传说', '至高'}

def known_cards():
    """Every card name seen so far: the runtime's card table plus today's reference descriptions."""
    try:
        cards = json.load(open(os.path.join(os.path.dirname(look.__file__), 'cards.json'), encoding='utf8'))
    except (OSError, ValueError):
        cards = {}
    return set(cards) | set(REF_DESC) | set(names_mod.LAGERS) | set(names_mod.SEALS)


def fix_shop_name(raw, desc, reread=None):
    """Buying side of the three tiers, for a knower title in a shop slot (raw None = the title line was not read).
    The name read and the description must agree among the names it could be confused with: every known name
    within 2 characters (1 for 2-character names), the name itself included. So a 双射之冠 read as the legal name
    双子之冠 becomes 双射之冠 when its description says so, and stays unconfirmed when the description cannot
    tell. A description alone never names a card; tier 3 re-reads the title from an enlarged crop.
    Returns (name, detail); name None = do not offer this slot (unconfirmed), name == raw = kept as read
    (a card never seen before, with no reference description to compare)."""
    known = KNOWN_CARDS

    def by_title(t):
        near = [n for n in known if _dist(t, n) <= (1 if min(len(n), len(t)) <= 2 else 2)]
        if not near:
            return t, f'{t}: unknown, kept as read'
        got, d = desc_choice(desc, near)
        if got and (got == t or _dist(t, got) <= (1 if len(got) <= 2 else 2)):
            return got, (f'known {t} + {d}' if got == t else f'{t}->{got} + {d}')
        if t in known and not any(n in REF_DESC for n in near if n != t):
            return t, f'known {t}, nothing similar to confuse'
        return None, f'{t}: unconfirmed ({d}; similar {sorted(near)[:4]})'

    got, how = by_title(raw) if raw else (None, 'no title')
    if got is None and reread:
        t = reread()
        if t and t != raw:
            got, how2 = by_title(t)
            how = f'{how} | reread {t}: {how2}'
    return got, how


def parse_slot(ls, x, y):
    box = [l for l in ls if x - 340 < l['cx'] < x + 95 and y - 205 < l['cy'] < y + 25]
    title = [l for l in ls if abs(l['cx'] - (x - 211)) <= 55 and abs(l['cy'] - (y - 167)) <= 12]
    row = [l for l in ls if abs(l['cy'] - (y - 167)) <= 14 and x - 300 < l['cx'] < x + 95]
    desc = ''.join(l['t'].replace(' ', '') for l in ls if x - 294 < l['cx'] < x + 80 and y - 150 < l['cy'] < y - 42)
    raw = re.sub('[^一-鿿]', '', title[0]['t']) if len(title) == 1 else None
    kind, name = names_mod.norm(raw) if raw else (None, None)
    fixed = None
    empty = any('暂无道具' in l['t'] for l in box)
    if KNOWN_CARDS and not empty and (raw is None or kind == 'knower'):
        def reread():
            r = look.look((x - 290, y - 182, x - 130, y - 152))[0]
            return re.sub('[^一-鿿]', '', min(r, key=lambda l: abs(l['cy'] - (y - 167)))['t']) if r else None
        got, fixed = fix_shop_name(name if raw else None, desc, reread)
        kind, name = names_mod.norm(got) if got else (kind, None)     # None: unconfirmed, not offered
    rarity = [l['t'].strip() for l in row if l['t'].strip() in RARITY]
    empty = any('暂无道具' in l['t'] for l in box)
    return dict(slot=SLOTS.index((x, y)), name=name, raw=raw, kind=kind, name_fix=fixed, rarity=rarity[0] if rarity else None,
                desc=desc, empty=empty, fated=('宿命' in desc or '无法卖出' in desc),
                editions=[w for w in ('恐惧', '狡猾', '愉悦', '怵悦') if re.search(w + '[：:]', desc)],
                lines=ocr_rows(box))

def read_price(ls, x, y):
    """Same agreement rule as pilot.shop: full-screen OCR price vs crop OCR of the money frame."""
    local = auto.price((x, y)); full = pilot.displayed_price(ls, x, y)
    if full and local not in (99, full): return None, (full, local)
    cost = full or local
    return (None if cost == 99 else cost), (full, local)

def stable_money():
    a = game.money(); time.sleep(.3); b = game.money()
    return a if a == b and a is not None and 0 <= a <= 150 else None

def screen_items(ls):
    items = []
    for x, y in SLOTS:
        p = parse_slot(ls, x, y)
        if p['empty'] or not p['name']:
            items.append((None, p)); continue
        price, raw = read_price(ls, x, y)
        p['price'] = price; p['price_reads'] = raw
        if price is None:
            items.append((None, p)); continue
        if p['name'] in market.LAGER:
            h = market.LAGER[p['name']][0]
            if '提升' not in p['desc'] or h not in p['desc']:      # OCR sanity, as market.offers
                items.append((None, p)); continue
        items.append((dict(name=p['name'], price=price, desc=p['desc']), p))
    return items


def reconcile(st, t):
    """Knower-count bookkeeping copied from pilot.shop."""
    count = re.search('知情者([0-9])/([0-9])', t)
    if count and int(count[1]) == len(st['knowers']) + 1 and st.get('pending'):
        st['knowers'].append(st['pending']); pilot.log('补记知情者', st['pending']['name']); st['pending'] = None
    while count and int(count[1]) > len(st['knowers']):
        st['knowers'].append(dict(id='named', name='未知知情者')); pilot.log('补记未知知情者')
    if count and int(count[1]) < len(st['knowers']):
        st['knowers'] = st['knowers'][:int(count[1])]; pilot.log('知情者按屏幕修正', count[1])
    if count and int(count[1]) != len(st['knowers']):
        pilot.log('知情者数量不符', t); return None
    if count: st['slots'] = int(count[2])
    pilot.save(st)
    return count


# ------------------------------------------------------------------ value policy, live adapter
class LiveValue(gx_mod.GrowthExp, vp.ValueTrial):
    """Uses ValueTrial.candidates / score_action / value and GrowthExp.score_action (force) unchanged."""
    def __init__(self):
        self.cfg = CFG
        self.configure(**dict(PARAMS['value'], weights=tuple(PARAMS['value']['weights']), **PARAMS['value_sell_variant']))
        self.gx = gx_mod.parse('force=' + ','.join(PARAMS['core_force']))


VT = LiveValue()

def sim_state(st):
    """The research valuation reads knowers / levels / max_plays / max_disc / slots / owned / no_face (+offline_eval)."""
    ks = []
    for k in st['knowers']:
        k = dict(k); ks.append(k)
    return dict(knowers=ks, levels={h: list(v) for h, v in st.get('levels', {}).items()}, max_plays=st['max_plays'],
                max_disc=st['max_disc'], slots=st['slots'], owned=list(st.get('owned', [])),
                no_face=st.get('no_face', False), offline_eval=True)


def best_action(st, shop, money, rnd):
    VT.st = sim_state(st); VT.money = money; VT.rnd = rnd; VT._cache = {}
    base = VT.value(VT.st)
    best, scored = None, []
    for kind, slot, i, new_st, cost, uses in VT.candidates(shop):
        if cost > VT.money: continue
        VT._swap_sells = VT.st['knowers'][i]['name'] if kind == 'swap' else None
        sc, gain = VT.score_action(base, kind, slot, new_st, cost, uses, shop)
        scored.append([kind, shop[slot]['name'], i, cost, round(sc, 4), round(gain, 4)])
        if sc > 0 and (best is None or sc > best[0]):
            best = (sc, kind, slot, i, new_st, cost, gain)
    return best, scored, base


def shop_step(st, shop, money, rnd, rerolls):
    """One step of ValueTrial.shop: ('act', best) | ('reroll', cost) | ('leave', None). Pure (no game I/O)."""
    p = VT.p
    best, scored, base = best_action(st, shop, money, rnd)
    if best:
        return 'act', best, scored, base
    left = len(CFG.targets) - rnd
    cost_r = CFG.reroll + getattr(CFG, 'reroll_step', 0) * rerolls
    room = st['slots'] > len(st['knowers']) or any(VT.refund(k) is not None for k in st['knowers'])
    room = room or p.get('reroll_full', False)
    reserve = 0 if left == 1 else p['reserve']
    if rerolls < p['rmax'] and room and money - cost_r >= reserve and left >= 1:
        return 'reroll', cost_r, scored, base
    return 'leave', None, scored, base


def knower_slot_y(ls):
    lab = next((l for l in ls if '知情者' in l['t'] and l['cx'] < 500 and l['cy'] < 400), None)
    return (lab['cy'] + 48) if lab else None


PITCH = 55        # kept for logs; the real pitch depends on how many knowers are HELD (calibrated 2026-12-17):
#   held 1-5: centres ~280, 344, 407, 471, 535 (pitch ~63);  held 6: ~280, 334, 389, 442, 497, 551 (pitch ~55)
#   held 7 (狂热): not measured -> name search fallback in open_knower
def pitch(n):
    return 63 if n <= 5 else 55


def ptext(pop):
    """Popup text with known OCR misreads fixed (names.ALIAS, e.g. 李生之冠 -> 孪生之冠)."""
    t = ''.join(l['t'].replace(' ', '') for l in pop)
    for bad, good in names_mod.ALIAS.items():
        if len(bad) >= 2: t = t.replace(bad, good)
    return t


def _dist(a, b):
    """Edit distance (insert / delete / substitute one character = 1)."""
    d = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, d[0] = d[0], i
        for j, cb in enumerate(b, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (ca != cb))
    return d[-1]


def title_of(pop):
    """The popup's name line: just below the 出售 button (centre x ~547, ~+43 px). Falls back to all popup text."""
    b = next((l for l in pop if l['t'].replace(' ', '') == '出售'), None)
    if b:
        t = [l for l in pop if 500 < l['cx'] < 600 and b['cy'] + 20 < l['cy'] < b['cy'] + 65]
        if t:
            return re.sub('[^一-鿿]', '', t[0]['t'])
    return None


REF_DESC = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ref_desc.json'), encoding='utf8'))


def desc_core(text):
    """A card description as compared: full-width / half-width forms unified (（ vs ( ), spaces dropped,
    edition and 宿命 text cut off."""
    import unicodedata
    t = unicodedata.normalize('NFKC', re.sub(r'\s', '', text or ''))
    return re.split('(?:宿命|恐惧|狡猾|愉悦|怵悦|狂热|节俭|镀银)[:：]', t)[0]


REF_CORE = {n: desc_core(v) for n, v in REF_DESC.items()}


def desc_score(name, text):
    """Similarity (0..1, both directions: missing and extra characters both count) of a description read on screen
    with the card's reference description. None when the card has no reference."""
    import difflib
    ref = REF_CORE.get(name)
    return difflib.SequenceMatcher(None, ref, desc_core(text), autojunk=False).ratio() if ref else None


def desc_choice(text, cands):
    """Which of cands does this description belong to? The best similarity must be >= 0.92 and 0.06 above the
    next candidate. Measured on 710 live shop reads: the true card scores 1.00 in 99% of reads (lowest 0.87,
    then refused), the most similar other card at most 0.88, the gap at least 0.117. So a card whose own reference
    is missing cannot be replaced by a same-template card (流淌之冠 vs 众者之冠: 0.88).
    Returns (name or None, detail)."""
    sc = sorted(((desc_score(n, text), n) for n in cands if n in REF_CORE), reverse=True)
    if not sc:
        return None, 'no reference description'
    (v, n), second = sc[0], (sc[1][0] if len(sc) > 1 else 0)
    if v >= .92 and v - second >= .06:
        return n, f'desc {n} {v:.2f} (next {second:.2f})'
    return None, f'desc unsure {n} {v:.2f} (next {second:.2f})'


def popup_desc(pop):
    """The description lines of a knower popup: below the name and rarity lines (出售 + ~75 .. +200 px), in the
    popup's own column, so shop offers beside the popup do not mix in."""
    b = next((l for l in pop if l['t'].replace(' ', '') == '出售'), None)
    if not b:
        return ''
    rows = sorted((l for l in pop if 430 < l['cx'] < 630 and b['cy'] + 75 < l['cy'] < b['cy'] + 200),
                  key=lambda l: (l['cy'], l['cx']))
    return ''.join(l['t'] for l in rows)


def match_name(pop, names, title=None):
    """Which held knower does this popup show (for selling)? Only the popup's name line is read as a name
    (any other text in the popup box, e.g. a shop offer next to it, is ignored for names):
      1 exact: a held name appears in the name line
      2 fuzzy: the name line is <= 1 character off exactly one held name (names of 3+ characters)
    and in both cases the description must point at the same card (desc_choice among the held knowers).
    A card without a reference description is accepted only by an exact name read.
    A description alone never names the card. tier 3 (enlarged re-read of the name line) is done by identify().
    Returns (name or None, detail). None means: do not sell."""
    txt = popup_desc(pop)
    title = title or title_of(pop)
    if not title:
        return None, 'no name line'

    def agree(n, how):
        if n not in REF_DESC:
            return (n, how + ' (no reference description)') if how.startswith('exact') else (None, how + ' but no reference description')
        got, d = desc_choice(txt, names)
        return (n, f'{how} + {d}') if got == n else (None, f'{how} but {d}')

    exact = [n for n in names if n in title]
    if len(exact) == 1:
        return agree(exact[0], f'exact {title}')
    ranked = sorted((_dist(title, n), n) for n in names)
    best = ranked[0]
    if best[0] == 1 and len(best[1]) >= 3 and (len(ranked) == 1 or ranked[1][0] > 1):
        return agree(best[1], f'fuzzy {title}->{best[1]}')
    return None, f'no unique name for {title}: {ranked[:2]}'


def reread_title(pop):
    """Tier 3: OCR an enlarged crop of the popup's name line again. None when there is no 出售 button."""
    b = next((l for l in pop if l['t'].replace(' ', '') == '出售'), None)
    if not b:
        return None
    ls = look.look((b['cx'] - 20, b['cy'] + 26, b['cx'] + 90, b['cy'] + 60))[0]
    if not ls:
        return None
    line = min(ls, key=lambda l: abs(l['cy'] - (b['cy'] + 43)))
    t = re.sub('[^一-鿿]', '', line['t'])
    for bad, good in names_mod.ALIAS.items():
        if len(bad) >= 2: t = t.replace(bad, good)
    return t or None


def identify(pop, names):
    """For selling. match_name (a name read that the description agrees with), and if that cannot decide, tier 3
    (enlarged re-read of the name line) then match_name again. A description alone never identifies the card."""
    got, how = match_name(pop, names)
    if got is None:
        t = reread_title(pop)
        if t:
            got, how2 = match_name(pop, names, title=t)
            how = f'{how} | reread {t}: {how2}'
    return got, how


def _popup(i, y):
    pilot.click(340, y, 1.0)
    ls2 = look.look()[0]
    pop = [l for l in ls2 if 400 < l['cx'] < 690 and y - 90 < l['cy'] < y + 230]   # popup box x 410-690
    return ls2, pop


def open_knower(st, i):
    """Open held knower i, found by its popup name (the list pitch / order is never trusted alone).
    Returns (y, popup lines, full lines); popup lines are [] when the knower was not found."""
    ls = look.look()[0]
    if any(l['t'].replace(' ', '') == '出售' for l in ls):          # a popup is still open: close it first
        close_popup(); ls = look.look()[0]
    y0 = knower_slot_y(ls)
    if y0 is None: return None, [], ls
    n = len(st['knowers'])
    order = [i] + sorted((j for j in range(n) if j != i), key=lambda j: abs(j - i))
    for j in order:
        y = y0 + pitch(n) * j
        ls2, pop = _popup(j, y)
        txt = ptext(pop)
        got, how = identify(pop, [k['name'] for k in st['knowers']])
        if got == st['knowers'][i]['name']:
            if how != 'exact': rec('name_fuzzy', want=got, how=how)
            if j != i: rec('knower_order_mismatch', want=st['knowers'][i]['name'], index=i, found_at=j)
            return y, pop, ls2
        rec('popup_retry', slot_index=j, y=y, want=st['knowers'][i]['name'], popup=ocr_rows(pop))
        close_popup()
    return None, [], look.look()[0]


def close_popup():
    pilot.click(1700, 160, .8)


def sell_price_crop(b):
    """Digit left of the 出售 label (coin icon, then the number at ~cx-69), read like auto.price."""
    from PIL import Image, ImageOps
    path = os.path.join(os.environ.get('TEMP', '.'), 'sp_sell_price.png')
    with Image.open(look.SHOT) as frame:
        roi = frame.crop((b['cx'] - 84, b['cy'] - 14, b['cx'] - 52, b['cy'] + 14))
    gray = ImageOps.autocontrast(roi.convert('L'))
    gray.resize((gray.width * 5, gray.height * 5), Image.Resampling.LANCZOS).save(path)
    lines = look.ocr(path, 'en-US')
    if len(lines) == 1 and re.fullmatch(r'[0-9]|1[0-9]', lines[0]['t'].strip()):
        return int(lines[0]['t'].strip())
    return None


SELL = dict(probe=False, confirm=False, inspect=False)


def inspect_knowers(st):
    """Read-only: open each held knower's popup, record name / 宿命 / sell button + shown price, close it.
    Used once to learn the sell UI; never clicks 出售."""
    out = []
    for i, k in enumerate(st['knowers']):
        y, pop, ls = open_knower(st, i)
        txt = ptext(pop)
        ok = match_name(pop, [x['name'] for x in st['knowers']])[0] == k['name']
        out.append(dict(i=i, knower=k, y=y, popup=ocr_rows(pop), name_ok=ok))
        rec('knower_inspect', knower=k, slot_index=i, y=y, popup=ocr_rows(pop), name_in_popup=ok,
            sell_word=bool(re.search('出售|卖出', txt)), fated_text=bool(re.search('宿命|无法卖出|不可出售', txt)),
            shot=save_shot(f'inspect{i}', look.SHOT))
        close_popup()
        ls2 = look.look()[0]
        if any(re.search('出售|卖出', l['t']) for l in ls2 if 380 < l['cx'] < 1000):
            rec('inspect_close_failed', ocr=ocr_rows(ls2), shot=save_shot('closefail', look.SHOT))
            raise SystemExit('弹窗未关闭，停止')
    return out

def sell_knower(st, i, item_price, money):
    """Sell knower instance i. Returns actual refund or None (nothing sold)."""
    k = st['knowers'][i]
    expected = VT.refund(k)
    y, pop, ls = open_knower(st, i)
    txt = ptext(pop)
    shot = save_shot('sellpopup', look.SHOT)
    sell_btn = next((l for l in pop if re.search('出售|卖出', l['t'])), None)
    shown = None
    if sell_btn:
        m = re.search(r'(\d{1,2})', sell_btn['t'])
        shown = int(m[1]) if m else None
        if shown is None:
            near = [l for l in pop if abs(l['cy'] - sell_btn['cy']) < 20 and re.fullmatch(r'\+?\d{1,2}', l['t'].strip())]
            shown = int(near[0]['t'].strip('+')) if near else None
        if shown is None:
            shown = sell_price_crop(sell_btn)
    rec('sell_popup', knower=k, slot_index=i, y=y, expected_refund=expected, shown_refund=shown,
        name_in_popup=(match_name(pop, [x['name'] for x in st['knowers']])[0] == k['name']), fated_text=bool(re.search('宿命|无法卖出|不可出售', txt)),
        popup=ocr_rows(pop), shot=shot)
    if SELL['probe']:
        close_popup()
        raise SystemExit('PROBE 卖出弹窗已记录，未点击出售')
    if identify(pop, [x['name'] for x in st['knowers']])[0] != k['name'] or not sell_btn or re.search('宿命|无法卖出|不可出售', txt):
        pilot.log('出售取消', k['name'], txt[:60]); close_popup(); return None
    if shown is None or expected is None or shown != expected:
        pilot.log('出售取消：售价未确认', k['name'], 'shown', shown, 'expected', expected); close_popup(); return None
    if money + shown < item_price:
        pilot.log('出售取消：售价不够买', k['name'], shown, money, item_price); close_popup(); return None
    pilot.click(sell_btn['cx'], sell_btn['cy'], 1.3)
    ls3 = look.look()[0]; t3 = pilot.text(ls3)
    if '确认' in t3 or '确定' in t3:
        btn = next((l for l in ls3 if l['t'].replace(' ', '') in ('确认', '确定', '确认出售')), None)
        rec('sell_confirm_dialog', ocr=ocr_rows(ls3), shot=save_shot('sellconfirm', look.SHOT))
        if not btn: raise SystemExit('出售确认框按钮未识别')
        pilot.click(btn['cx'], btn['cy'], 1.3)
        ls3 = look.look()[0]; t3 = pilot.text(ls3)
    after = pilot.settled_balance(money + shown)
    count = re.search('知情者([0-9])/([0-9])', t3)
    sold = count and int(count[1]) == len(st['knowers']) - 1
    rec('sell_result', knower=k, before=money, after=after, refund=(after - money) if after is not None else None,
        expected_refund=expected, shown_refund=shown, count_after=count.groups() if count else None, sold=bool(sold),
        shot=save_shot('sellafter', look.SHOT))
    if not sold or after is None or after - money != shown:
        raise SystemExit('出售结果未确认，停止')
    st['knowers'].pop(i)
    if k['name'] in st.get('owned', []): st['owned'].remove(k['name'])
    pilot.save(st); pilot.log('出售', k['name'], 'paid', k.get('paid'), 'refund', after - money, after)
    return after - money


def value_shop(st, ls):
    """E_s shop: the ValueTrial.shop loop (12 steps, rmax rerolls, reserve) on the live screen."""
    p = VT.p
    rnd = int(st['cur_round'].split('/')[0]); total = int(st['cur_round'].split('/')[1])
    left = len(CFG.targets) - rnd
    rerolls = 0
    for step in range(12):
        pilot.check()
        ls = look.look()[0]; t = pilot.text(ls)
        if '桌边服务' not in t or '下一回合' not in t or '领取' in t or '确认' in t: return False
        if reconcile(st, t) is None and '知情者' in t: return False
        money = stable_money()
        if money is None:
            time.sleep(.8); money = stable_money()
        if money is None:
            pilot.log('停止，钱读不到'); return False
        if SELL['inspect'] and st['knowers'] and step == 0:
            SELL['inspect'] = False
            inspect_knowers(st)
            ls = look.look()[0]
        items = screen_items(ls)
        shop = [it for it, _ in items]
        t0 = time.perf_counter()
        what, arg, scored, base = shop_step(st, shop, money, rnd, rerolls)
        best = arg if what == 'act' else None
        ms = round((time.perf_counter() - t0) * 1000)
        cost_r = CFG.reroll + getattr(CFG, 'reroll_step', 0) * rerolls
        rec('shop_screen', round=st['cur_round'], step=step, rerolls=rerolls, money=money, slots_parsed=[q for _, q in items],
            base_value=round(base, 4), scored=scored, choice=(best[1:4] + (best[5], round(best[0], 3)) if best else None),
            knowers=knower_view(st), levels=st.get('levels', {}), dec_ms=ms, reroll_cost_model=cost_r,
            reroll_lines=[[l['t'], l['cx'], l['cy']] for l in ls if abs(l['cx'] - 748) < 140 and abs(l['cy'] - 967) < 30],
            shot=save_shot('shop'))
        pilot.log('E_s商店', money, [(it['name'], it['price']) if it else None for it in shop],
                  ('选择', best[1], shop[best[2]]['name'], best[3], best[5], round(best[0], 3)) if best else '无')
        if best:
            sc, kind, slot, i, new_st, cost, gain = best
            item = shop[slot]; x, y = SLOTS[slot]
            sold_rec = None
            if kind == 'swap':
                sold_rec = dict(st['knowers'][i])
                refund = sell_knower(st, i, item['price'], money)
                if refund is None:
                    rec('swap_aborted', item=item, knower=sold_rec); close_popup(); return True   # nothing changed: leave the shop
                money = stable_money() or (money + refund)
                ls = look.look()[0]
            verify = parse_slot(ls, x, y); vprice, _ = read_price(ls, x, y)
            if verify['name'] != item['name'] or vprice not in (None, item['price']):
                rec('buy_aborted', item=item, verify=verify, after_sale=bool(sold_rec)); pilot.log('购买前核对失败', item['name'])
                return False
            if item['price'] > money:
                rec('buy_aborted', item=item, money=money, after_sale=bool(sold_rec)); return False
            rec_k = None
            if item['name'] not in market.LAGER:
                rec_k = VT.rec_for(item)                     # id, name, paid, fated, editions
            st['pending'] = rec_k; pilot.save(st)
            pilot.click(x, y, 1.25)
            after = pilot.settled_balance(money - item['price'])
            if after != money - item['price']:
                pilot.log('交易待核实', money, item['name'], item['price'], after)
                rec('buy_unverified', item=item, before=money, after=after); return False
            if rec_k:
                st['knowers'].append(rec_k)
            else:
                h, b, r = market.LAGER[item['name']]; a, c = st['levels'].get(h, advise.BASE[h]); st['levels'][h] = [a + b, c + r]
            st['pending'] = None; st.setdefault('owned', []).append(item['name']); pilot.save(st)
            pilot.log('买入', item['name'], item['price'], after, rec_k)
            rec('buy', action=kind, item=item, slot=slot, before=money, after=after, sold=sold_rec, score=round(sc, 4),
                gain=round(gain, 4), knowers=knower_view(st))
            continue
        if what == 'reroll':
            if not any(l['t'].strip() == '更换' and abs(l['cx'] - 748) < 25 for l in ls):
                pilot.log('更换按钮未识别'); return False
            pilot.click(*REROLL, 1.55)
            after = stable_money()
            rec('reroll', before=money, after=after, cost_model=cost_r, cost_actual=(money - after) if after is not None else None)
            if after is None or after == money:
                pilot.log('更换未确认'); return False
            rerolls += 1
            continue
        return any(l['t'].replace(' ', '') == '下一回合' and abs(l['cx'] - 1203) < 25 and abs(l['cy'] - 967) < 20 for l in ls)
    return True


# ------------------------------------------------------------------ CAL: knower-list calibration run (not a strategy)
CAL = dict(last=None, sold_round=None, deep=[5, 4, 3])

def calibrate(st, why):
    """Read-only: click every slot at y0 + PITCH*j, record which knower's popup opens and where 出售 is."""
    ls = look.look()[0]
    if any(l['t'].replace(' ', '') == '出售' for l in ls):
        close_popup(); ls = look.look()[0]
    lab = next((l for l in ls if '知情者' in l['t'] and l['cx'] < 500 and l['cy'] < 400), None)
    y0 = knower_slot_y(ls)
    names = [k['name'] for k in st['knowers']]
    rows = []
    shot = save_shot(f'callist{len(names)}', look.SHOT)
    for j in range(len(names)):
        y = y0 + pitch(len(names)) * j
        ls2, pop = _popup(j, y)
        txt = ptext(pop)
        got = match_name(pop, names)[0]
        hit = [got] if got else []
        btn_ = next((l for l in pop if l['t'].replace(' ', '') == '出售'), None)
        rows.append(dict(slot=j, click_y=y, popup_names=hit, expected=names[j], ok=(hit == [names[j]]),
                         sell_btn=[btn_['cx'], btn_['cy']] if btn_ else None,
                         fated_text=bool(re.search('宿命|无法卖出', txt))))
        close_popup()
    rec('calibration', why=why, count=len(names), label=[lab['t'], lab['cx'], lab['cy']] if lab else None,
        y0=y0, pitch=pitch(len(names)), rows=rows, shot=shot)
    pilot.log('标定', len(names), '张', ['%d:%s%s' % (r['slot'], (r['popup_names'] or ['?'])[0], '' if r['ok'] else '✗') for r in rows])
    CAL['last'] = tuple(names)
    return rows


def cal_shop(st, ls):
    rnd = st['cur_round']; rerolls = 0
    for step in range(14):
        pilot.check()
        ls = look.look()[0]; t = pilot.text(ls)
        if '桌边服务' not in t or '下一回合' not in t or '领取' in t or '确认' in t: return False
        if reconcile(st, t) is None and '知情者' in t: return False
        if st['knowers'] and tuple(k['name'] for k in st['knowers']) != CAL['last']:
            calibrate(st, 'count/order changed'); ls = look.look()[0]
        if CAL.get('five') == []:
            raise SystemExit('CAL5 完成：持有 5 张时的卖卡测试已做完')
        money = stable_money()
        if money is None: pilot.log('停止，钱读不到'); return False
        if CAL.get('five') and len(st['knowers']) == 5:
            i = CAL['five'][0]
            if st['knowers'][i].get('fated') or not isinstance(st['knowers'][i].get('paid'), int):
                raise SystemExit('CAL5 目标卡不可卖，停止')
            CAL['five'].pop(0)
            refund = sell_knower(st, i, 0, money)
            rec('cal_sell', mode='held5', index=i, refund=refund)
            continue
        full = len(st['knowers']) >= st['slots']
        nonfated = [i for i, k in enumerate(st['knowers']) if not k.get('fated') and isinstance(k.get('paid'), int)]
        if full and CAL['sold_round'] != rnd and nonfated:
            want = CAL['deep'][0]; CAL['deep'] = CAL['deep'][1:] + CAL['deep'][:1]
            i = min(nonfated, key=lambda j: abs(j - want))
            CAL['sold_round'] = rnd
            refund = sell_knower(st, i, 0, money)
            rec('cal_sell', want_slot=want, index=i, refund=refund)
            continue
        items = screen_items(ls)
        held = {k['name'] for k in st['knowers']}
        cands = [(it['price'], q['slot'], it, q) for it, q in items if it and it['name'] not in market.LAGER
                 and q.get('kind') != 'seal' and it['name'] not in names_mod.SEALS and (q.get('rarity') or q.get('kind') == 'knower')
                 and it['name'] not in held and it['price'] <= money]
        if not full and cands:
            price, slot, item, q = min(cands, key=lambda c: c[0])
            x, y = SLOTS[slot]
            rec_k = dict(id=vp.IDS.get(item['name'], 'named'), name=item['name'], paid=price, fated=q['fated'])
            st['pending'] = rec_k; pilot.save(st)
            pilot.click(x, y, 1.25)
            after = pilot.settled_balance(money - price)
            if after != money - price:
                pilot.log('交易待核实', money, item['name'], price, after); return False
            st['knowers'].append(rec_k); st['pending'] = None; st.setdefault('owned', []).append(item['name']); pilot.save(st)
            pilot.log('标定买入', item['name'], price, after, '宿命' if q['fated'] else '')
            rec('buy', action='cal_buy', item=item, before=money, after=after, knowers=knower_view(st))
            continue
        cost_r = CFG.reroll + rerolls
        if not full and money >= cost_r + 3 and any(l['t'].strip() == '更换' and abs(l['cx'] - 748) < 25 for l in ls):
            pilot.click(*REROLL, 1.55); after = stable_money()
            rec('reroll', before=money, after=after, cost_model=cost_r, cost_actual=(money - after) if after is not None else None)
            if after is None or after == money: pilot.log('更换未确认'); return False
            rerolls += 1; continue
        return any(l['t'].replace(' ', '') == '下一回合' and abs(l['cx'] - 1203) < 25 for l in ls)
    return True


# B: record the released shop screens without changing them
_offers = market.offers
def recording_offers(st, ls, **kw):
    rows = _offers(st, ls, **kw)
    if RUN['file'] and RUN['arm'] == 'B' and not kw:
        try:
            items = screen_items(ls)
            rec('shop_screen', round=st.get('cur_round'), money=LAST['money'] if time.time() - LAST['money_t'] < 6 else None,
                slots_parsed=[q for _, q in items], offers=[[r[0], r[1], r[2], r[3]] for r in rows],
                knowers=knower_view(st), levels=st.get('levels', {}),
                reroll_lines=[[l['t'], l['cx'], l['cy']] for l in ls if abs(l['cx'] - 748) < 140 and abs(l['cy'] - 967) < 30],
                shot=save_shot('shop'))
        except Exception:
            rec('collector_error', where='shop', err=traceback.format_exc()[-600:])
    return rows
market.offers = recording_offers

_click = pilot.click
def click_hook(x, y, delay=.7):
    if RUN['file'] and RUN['arm'] == 'B' and ((x, y) in SLOTS or (x, y) == REROLL):
        rec('click', click='buy' if (x, y) in SLOTS else 'reroll', x=x, y=y,
            money_before=LAST['money'] if time.time() - LAST['money_t'] < 8 else None)
    return _click(x, y, delay)
pilot.click = click_hook

RELEASED_SHOP = pilot.shop


# ------------------------------------------------------------------ menu flow
def page():
    ls = look.look()[0]; return ls, pilot.text(ls)

def btn(ls, name): return next((l for l in ls if l['t'].replace(' ', '') == name), None)

def refill_guard(ls, t):
    if any(w in t for w in ('补充', '行程不足', '购买铁币', '铁币不足')):
        c = btn(ls, '取消')
        if c: pilot.click(c['cx'], c['cy'], 2)
        raise SystemExit('出现补充提示，停止（不补充）')

def start_run(char, rounds, diff):
    for _ in range(15):
        pilot.check()
        ls, t = page(); refill_guard(ls, t)
        if f'回合1/{rounds}' in t and '回合开始' in t:
            return 'banner'
        if '开始竞秘' not in t and (any(w in t for w in ('领取奖励', '竞秘失败', '点击空白处继续', '点击任意处继续'))
                                     or ('红藤尽头' in t and btn(ls, '结算')) or (btn(ls, '重新挑战') and btn(ls, '退出'))):
            # (the level page also shows the node name 红藤尽头: it is a settlement only with the 结算 button)
            after_run(more=True); continue                 # leftover settlement of a previous run: skip, retry
        if '开始竞秘' in t:
            if f'难度{"Ⅲ" if diff == "III" else diff}' not in t and f'难度{diff}' not in t:
                raise SystemExit(f'难度不是 {diff}，停止')
            campaign.new_run(); pilot.log('研究 开新局', char, diff); pilot.click(1666, 986, 4); continue
        if btn(ls, '挑战') and char in t:
            pilot.click(1680, 950, 3); continue
        if ('出牌' in t or '弃牌' in t) and f'/{rounds}' in t:
            st = advise.load_state()
            if st.get('cur_round') is None and not st.get('knowers'):
                return 'in_round1'
            raise SystemExit('已在对局中，不是新局，停止')
        time.sleep(1.5)
    raise SystemExit('没能进入第 1 回合')

def after_run(more):
    """Settlement: never claim rewards. more=True -> 重新挑战 (new run); False -> leave the settlement closed."""
    for _ in range(30):
        pilot.check()
        ls, t = page(); refill_guard(ls, t)
        if '红藤尽头' in t and btn(ls, '结算'):
            pilot.click(699, 969, 4); continue
        if ('点击空白处继续' in t or '点击任意处继续' in t) and '回合' not in t:
            pilot.click(960, 900, 3); continue
        if '领取奖励' in t:
            skip, retry = btn(ls, '跳过'), btn(ls, '重新挑战')
            if skip: pilot.log('跳过领奖'); pilot.click(skip['cx'], skip['cy'], 4); continue
            if retry:
                if not more: return 'settled'
                campaign.new_run(); pilot.log('研究 重新挑战'); pilot.click(retry['cx'], retry['cy'], 5); return 'retry'
            raise SystemExit('结算页按钮未确认')
        if btn(ls, '重新挑战') and btn(ls, '退出'):
            if not more: return 'settled'
            b = btn(ls, '重新挑战'); campaign.new_run(); pilot.log('研究 重新挑战')
            pilot.click(b['cx'], b['cy'], 5); return 'retry'
        if btn(ls, '挑战') or '开始竞秘' in t:
            return 'menu'
        time.sleep(1.2)
    raise SystemExit('结算流程未完成')


# ------------------------------------------------------------------ one run
def one_run(arm, char, rounds, diff, resume=None, note=''):
    rid = resume or time.strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:6]
    (HERE / 'release_runs').mkdir(exist_ok=True)
    shots = HERE / 'shots' / rid; shots.mkdir(parents=True, exist_ok=True)
    f = HERE / 'release_runs' / f'{rid}.jsonl'
    seq = sum(1 for _ in open(f, encoding='utf8')) if resume and f.exists() else 0
    RUN.update(id=rid, file=f, shots=shots, seq=seq, arm=arm)
    HAND_CTX['prev'] = None; STATS.clear(); RUN['errs'] = 0; RUN['exc'] = 0
    pilot.ENHANCED = True; pilot.VERIFY_SELECTION = True
    pilot.shop = value_shop if arm == 'E_s' else cal_shop if arm == 'CAL' else RELEASED_SHOP
    CAL.update(last=None, sold_round=None)
    if SELL.get('cal5'): CAL['five'] = [4, 3]
    st = advise.load_state()
    commit, bad = verify_sources()
    if resume:
        rec('resume', state=dict(round=st.get('cur_round'), knowers=knower_view(st)), note=note)
    else:
        rec('run_start', char=char, difficulty=diff, rounds=rounds, code=CODE_VERSION, release_commit=commit,
            research_commit=os.popen(f'git -C "{REPO}" rev-parse --short HEAD').read().strip(),
            params=(PARAMS if arm == 'E_s' else dict(enhanced=True, shop='released pilot.shop + select_lagers', sell=False)),
            leftover=dict(N=leftover.N, K=leftover.K, FLOOR=leftover.FLOOR, MARGIN=leftover.MARGIN, Z=leftover.Z),
            modules=module_report(), source_mismatch=bad, max_plays=st.get('max_plays'), max_disc=st.get('max_disc'),
            slots=st.get('slots'), note=note)
    t0 = time.time(); err = None
    for attempt in range(60):
        err = None
        try: pilot.run()
        except SystemExit as e: err = str(e); pilot.log('停止', e)
        except Exception as e:
            rec('runner_exception', err=traceback.format_exc()[-800:])
            pilot.log('异常', repr(e)[:200]); RUN['exc'] = RUN.get('exc', 0) + 1
            if RUN['exc'] < 4: time.sleep(2); continue
            err = 'exception ' + repr(e)[:200]
        if err and any(k in err for k in ('鼠标', '前台', '失焦')):
            rec('pause', reason=err[:120]); time.sleep(3); continue
        if err and not err.startswith(('F8', 'PROBE', 'CAL5', '出现补充', '出售', '停止')) and RUN.get('errs', 0) < 5 \
                and not (RUNTIME / 'card.stop').exists():
            RUN['errs'] = RUN.get('errs', 0) + 1                      # campaign.py: retry up to 6 errors
            rec('retry_after_error', err=err[:200], n=RUN['errs']); time.sleep(2); continue
        if err is None:
            ls, t = page()
            if not any(w in t for w in ('竞秘失败', '领取奖励', '重新挑战', '红藤尽头', '结算')):
                rec('resume_loop', reason=pilot.LAST[:200]); time.sleep(2); continue   # pilot idle-timeout: keep going
        break
    st = advise.load_state()
    ls, t = page()
    won = ('竞秘成功' in t or '红藤尽头' in t) and '失败' not in t
    lost = '竞秘失败' in t or ('失败' in t and '领取奖励' in t)
    res = 'win' if won else 'loss' if lost else 'unknown'
    rec('run_end', result=res, last_round=st.get('cur_round'), error=err, final_pred=st.get('pred'),
        knowers=knower_view(st), levels=st.get('levels', {}), owned=st.get('owned', []), secs=round(time.time() - t0),
        stats=dict(STATS), ocr=ocr_rows(ls), shot=save_shot('final'))
    return rid, res, err


KNOWN_CARDS = known_cards()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--schedule', default='', help='comma list of arms, e.g. E_s,B,E_s')
    ap.add_argument('--arm', choices=['B', 'E_s', 'CAL'])
    ap.add_argument('--char', default='阿芙'); ap.add_argument('--rounds', type=int, default=14)
    ap.add_argument('--diff', default='III'); ap.add_argument('--resume')
    ap.add_argument('--check', action='store_true'); ap.add_argument('--sell-probe', action='store_true')
    ap.add_argument('--cal5', action='store_true', help='CAL: with 5 held, sell slot 5 then slot 4, then stop')
    ap.add_argument('--inspect', action='store_true', help='once: open held-knower popups read-only')
    ap.add_argument('--note', default='')
    a = ap.parse_args()
    for k, v in module_report().items(): print(f'{k:28s} {v}')
    commit, bad = verify_sources()
    print('release commit', commit, '| source mismatch', bad or 'none')
    print('targets', CFG.targets, 'reroll', CFG.reroll, getattr(CFG, 'reroll_step', None))
    if bad: raise SystemExit('module check failed')
    if a.check: return
    SELL['probe'] = a.sell_probe; SELL['inspect'] = a.inspect; SELL['cal5'] = a.cal5
    arms = [x for x in a.schedule.split(',') if x] or [a.arm]
    if a.resume:
        rid, res, err = one_run(arms[0], a.char, a.rounds, a.diff, a.resume, a.note)
        print('RUN', rid, res, err, flush=True); return
    done = []
    for i, arm in enumerate(arms):
        pilot.check()
        if (HERE / 'stop_after').exists(): print('stop_after present'); break
        start_run(a.char, a.rounds, a.diff)
        st = advise.load_state()
        if st.get('slots') != 6 and not st.get('knowers') and st.get('cur_round') is None:
            # campaign.new_run copies the previous run's cap (a 狂热 edition: 知情者上限+1); 阿芙 starts at 6
            pilot.log('新局知情者上限从', st.get('slots'), '重置为 6（上一局狂热词条遗留）')
            st['slots'] = 6; pilot.save(st)
        if st.get('max_plays') != 3 or st.get('slots') != 6 or st.get('knowers'):
            raise SystemExit(f'新局状态异常 {st.get("max_plays")} {st.get("slots")} {len(st.get("knowers", []))}')
        rid, res, err = one_run(arm, a.char, a.rounds, a.diff, None, a.note)
        done.append((arm, rid, res)); print('RUN', i + 1, arm, rid, res, err, flush=True)
        RUN['file'] = None
        if res == 'unknown':
            print('STOP: run ended in an unknown state', err, flush=True); break
        after_run(more=i + 1 < len(arms))
    print('DONE', done, flush=True)


if __name__ == '__main__':
    try: main()
    except SystemExit as e:
        print('STOPPED', e, flush=True)
