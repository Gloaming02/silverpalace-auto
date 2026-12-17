"""Offline test of card-name identification (no game). Exits 1 on any wrong card.
SELL (held knower popups, 17 real popups): the name line gets 1 or 2 wrong characters or is lost, the name is
  removed from every other line. A sale needs a name read that the description agrees with; a description alone
  never decides, and tier 3 (enlarged re-read of the real image) is tried when nothing else decides.
BUY (shop slots, real shop screens): the title gets 1 or 2 wrong characters; parse_slot must give the real card
  (fuzzy title + description, or tier-3 re-read of the real image) or keep the damaged name, never another card.
Fixed cases: the PR #15 review case (双射之冠 + 双子之冠 held, no name, half a description)."""
import json, random, sys
from collections import Counter
import replay_shots as RS
R, look, game, cur = RS.setup()
bad_total = 0
CH = '李墨默孪双射子生之冠契合月风霜血金辐跳特权节俭同盟苦修刺客口日人入八又'
rng = random.Random(7)


def damage(name, k):
    b = list(name)
    for i in rng.sample(range(len(b)), min(k, len(b))):
        b[i] = rng.choice([x for x in CH if x != b[i]])
    return ''.join(b)


# ---- fixed review case
held = ['双射之冠', '双子之冠', '饱和集']
pop = [dict(t='出售', cx=511, cy=330), dict(t='普通', cx=547, cy=396),
       dict(t='打出的传闻包含成对类型', cx=533, cy=424), dict(t='+8可信度', cx=468, cy=453)]
got = R.match_name(pop, held)
print('review case (no name, half description):', got)
bad_total += got[0] is not None

# ---- sell
cases = [c for c in json.load(open(RS.CASES, encoding='utf8')) if c['kind'] == 'popup']
pops = []
for c in cases:
    cur['file'] = str(RS.SHOTS / c['run'] / c['shot'])
    ls = look.look()[0]
    pops.append((c, [l for l in ls if 400 < l['cx'] < 690 and c['y'] - 90 < l['cy'] < c['y'] + 230]))
for mode, k in (('1 char', 1), ('2 chars', 2), ('name line lost', 0)):
    cnt = Counter()
    for c, pop in pops:
        truth = c['shown']; b = next((l for l in pop if l['t'].replace(' ', '') == '出售'), None)
        cur['file'] = str(RS.SHOTS / c['run'] / c['shot'])
        for _ in range(10):
            rest = [l for l in pop if truth not in l['t'] and not (500 < l['cx'] < 600 and b['cy'] + 20 < l['cy'] < b['cy'] + 65)]
            p2 = rest + ([dict(t=damage(truth, k), cx=547, cy=b['cy'] + 43)] if k else [])
            for tier3 in (False, True):
                g, how = (R.match_name(p2, c['held']) if not tier3 else
                          R.match_name(p2, c['held'], title=R.reread_title(p2)) if R.match_name(p2, c['held'])[0] is None
                          else R.match_name(p2, c['held']))
                key = ('right' if g == truth else 'refused' if g is None else 'WRONG') + (' +tier3' if tier3 else '')
                cnt[key] += 1
                if g and g != truth: print('  SELL WRONG', mode, truth, c['held'], how); bad_total += 1
    print('sell', mode, dict(sorted(cnt.items())))

# ---- buy
shops = [c for c in json.load(open(RS.CASES, encoding='utf8')) if c['kind'] == 'shop']
rng2 = random.Random(3); shops = rng2.sample(shops, 40)
cnt = {1: Counter(), 2: Counter()}; same = Counter()
for c in shops:
    cur['file'] = str(RS.SHOTS / c['run'] / c['shot'])
    ls = look.look()[0]
    game.money()
    for x, y in R.SLOTS:
        p = R.parse_slot(ls, x, y)
        log = next((q for q in c['logged'] if q['slot'] == p['slot']), None)
        same['same' if log is None or log['name'] == p['name'] else 'diff'] += 1
        truth = p['name']
        if p['kind'] != 'knower' or truth not in R.REF_DESC or len(truth) < 3:
            continue
        title = [l for l in ls if abs(l['cx'] - (x - 211)) <= 55 and abs(l['cy'] - (y - 167)) <= 12]
        if len(title) != 1: continue
        for k in (1, 2):
            for _ in range(3):
                bad = damage(truth, k)
                ls2 = [dict(l, t=bad) if l is title[0] else l for l in ls]
                g = R.parse_slot(ls2, x, y)['name']
                r = 'right' if g == truth else 'kept as read' if g == bad else 'WRONG'
                cnt[k][r] += 1
                if r == 'WRONG': print('  BUY WRONG', truth, bad, g); bad_total += 1
print('buy: undamaged parse vs live log', dict(same))
for k in (1, 2): print(f'buy {k} wrong char(s)', dict(cnt[k]))
print('PASS' if not bad_total else f'FAIL {bad_total} wrong')
sys.exit(1 if bad_total else 0)
