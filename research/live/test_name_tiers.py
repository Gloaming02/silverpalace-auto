"""Offline test of card-name identification (no game). Exits 1 on any wrong card.
SELL (held knower popups, 17 real popups): the name line gets 1 or 2 wrong characters or is lost, the name is
  removed from every other line. A sale needs a name read that the description agrees with; a description alone
  never decides, and tier 3 (enlarged re-read of the real image) is tried when nothing else decides.
BUY (shop slots, real shop screens): the title gets 1 or 2 wrong characters; parse_slot must give the real card
  (fuzzy title + description, or tier-3 re-read of the real image) or keep the damaged name, never another card.
Fixed cases from the PR #15 reviews:
  a 双射之冠 + 双子之冠 held, no name line, half a description -> no sale
  b a 双射之冠 read as the legal name 双子之冠 (shop and popup) -> never 双子之冠
  c no name line, half a description, a neighbouring offer's name inside the popup box -> no sale
  e a 流淌之冠 slot whose own reference is missing or bad must not become the same-template 众者之冠
  d a shop slot whose title line was not read -> tier 3 re-read (real image) or nothing, never another card
Sweeps: a title replaced by another legal, similar name (held / known) must never give that name;
a popup without its name line but with another held name beside it must never give that name."""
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
print('a  no name, half description:', got)
bad_total += got[0] is not None
d2 = R.REF_DESC['双射之冠']
got = R.fix_shop_name('双子之冠', d2)
print('b  shop 双射之冠 read 双子之冠:', got); bad_total += got[0] == '双子之冠'
got = R.match_name([dict(t='出售', cx=511, cy=330), dict(t='双子之冠', cx=547, cy=373), dict(t=d2, cx=533, cy=424)], held)
print('b  popup 双射之冠 read 双子之冠:', got); bad_total += got[0] == '双子之冠'
got = R.match_name([dict(t='出售', cx=511, cy=330), dict(t='双射之冠', cx=547, cy=373), dict(t=d2, cx=533, cy=424)], held)
print('b  popup 双射之冠 read right, 双子之冠 also held:', got); bad_total += got[0] not in ('双射之冠', None)
got = R.fix_shop_name('双子之冠', R.REF_DESC['双子之冠'])
print('b  shop real 双子之冠:', got); bad_total += got[0] not in ('双子之冠', None)
got = R.match_name([dict(t='出售', cx=511, cy=330), dict(t='打出的传闻包含成对类型+8可信度', cx=533, cy=424),
                    dict(t='双子之冠', cx=650, cy=300)], held)
print('c  no name line, neighbour name in the box:', got); bad_total += got[0] is not None
saved = R.REF_DESC.pop('流淌之冠'), R.REF_CORE.pop('流淌之冠')
for t in ('流淌之冠', '流淌之冖', None):
    got = R.fix_shop_name(t, '打出的传闻包含连环类型+12可信度')
    print(f'e  流淌之冠 slot read {t}, its reference missing:', got); bad_total += got[0] == '众者之冠'
R.REF_DESC['流淌之冠'], R.REF_CORE['流淌之冠'] = saved
got = R.fix_shop_name('流淌之冠', '打出的传闻包含连环类型+12可信度狡猾:可信度+10')
print('e  流淌之冠 with edition text:', got); bad_total += got[0] != '流淌之冠'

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

swap = Counter()
for c, pop in pops:
    truth = c['shown']; b = next((l for l in pop if l['t'].replace(' ', '') == '出售'), None)
    rest = [l for l in pop if truth not in l['t'] and not (500 < l['cx'] < 600 and b['cy'] + 20 < l['cy'] < b['cy'] + 65)]
    for other in c['held']:
        if other == truth: continue
        g1 = R.match_name(rest + [dict(t=other, cx=547, cy=b['cy'] + 43)], c['held'])[0]      # legal name misread
        g2 = R.match_name(rest + [dict(t=other, cx=650, cy=b['cy'] - 30)], c['held'])[0]      # neighbour, no name line
        for tag, g in (('title swapped to another held name', g1), ('neighbour name, no name line', g2)):
            swap[(tag, 'WRONG' if g == other else 'right' if g == truth else 'refused')] += 1
            if g == other: print('  SELL WRONG', tag, truth, '->', other); bad_total += 1
for k, v in sorted(swap.items()): print('sell', k, v)

# ---- buy
shops = [c for c in json.load(open(RS.CASES, encoding='utf8')) if c['kind'] == 'shop']
rng2 = random.Random(3); shops = rng2.sample(shops, 40)
cnt = {1: Counter(), 2: Counter(), 'swap': Counter(), 'lost': Counter()}; same = Counter()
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
        sib = [n for n in R.KNOWN_CARDS if n != truth and len(n) >= 3 and R._dist(n, truth) <= 2 and n in R.REF_DESC]
        for other in rng.sample(sib, min(3, len(sib))):
            ls2 = [dict(l, t=other) if l is title[0] else l for l in ls]
            g = R.parse_slot(ls2, x, y)['name']
            cnt['swap'][('right' if g == truth else 'WRONG' if g == other else 'not offered' if g is None else f'other {g}')] += 1
            if g == other: print('  BUY WRONG swap', truth, other); bad_total += 1
        ls2 = [l for l in ls if l is not title[0]]
        g = R.parse_slot(ls2, x, y)['name']
        cnt['lost']['right' if g == truth else 'not offered' if g is None else 'WRONG'] += 1
        if g not in (truth, None): print('  BUY WRONG lost title', truth, g); bad_total += 1
print('buy: undamaged parse vs live log', dict(same))
print('buy title swapped to a similar legal name', dict(cnt['swap']))
print('buy title line lost', dict(cnt['lost']))
for k in (1, 2): print(f'buy {k} wrong char(s)', dict(cnt[k]))
print('PASS' if not bad_total else f'FAIL {bad_total} wrong')
sys.exit(1 if bad_total else 0)
