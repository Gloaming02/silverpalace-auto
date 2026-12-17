"""Offline test of the sell-side name identification tiers on the real sell popups (no game).
Every real popup is damaged the way OCR damages names: the name line gets 1 or 2 wrong characters, or is lost,
and the card name is removed from every other line too. Expected: never the wrong card.
Also: the 3 game-9 misclick popups (加冕 shown while 流淌之冠 was wanted) must never be taken for 流淌之冠."""
import json, random, sys
from collections import Counter
import replay_shots as RS
R, look, game, cur = RS.setup()

cases = [c for c in json.load(open(RS.CASES, encoding='utf8')) if c['kind'] == 'popup']
pops = []
for c in cases:
    cur['file'] = str(RS.SHOTS / c['run'] / c['shot'])
    ls = look.look()[0]
    pop = [l for l in ls if 400 < l['cx'] < 690 and c['y'] - 90 < l['cy'] < c['y'] + 230]
    pops.append((c, pop))

# tier 3 on real images: enlarged re-read of the name line
t3 = Counter()
for c, pop in pops:
    cur['file'] = str(RS.SHOTS / c['run'] / c['shot'])
    t = R.reread_title(pop)
    t3['right' if t == c['shown'] else f'other:{t}'] += 1
print('tier 3 re-read of the real name line:', dict(t3))

CH = '李墨默孪双射子生之冠契合月风霜血金辐跳特权节俭同盟苦修刺客口日人入八又'
rng = random.Random(7)
old = lambda pop, held, title: R.match_name.__wrapped__(pop, held, title) if hasattr(R.match_name, '__wrapped__') else None
res = {}
for mode in ('1 char', '2 chars', 'no name line'):
    for use_desc in (False, True):
        cnt = Counter()
        saved = R.REF_DESC
        if not use_desc: R.REF_DESC = {}
        for c, pop in pops:
            truth = c['shown']; b = next((l for l in pop if l['t'].replace(' ', '') == '出售'), None)
            if not b: continue
            for _ in range(40):
                bad = list(truth)
                k = {'1 char': 1, '2 chars': 2}.get(mode, 0)
                for i in rng.sample(range(len(bad)), min(k, len(bad))):
                    bad[i] = rng.choice([x for x in CH if x != bad[i]])
                rest = [l for l in pop if truth not in l['t'] and not (500 < l['cx'] < 600 and b['cy'] + 20 < l['cy'] < b['cy'] + 65)]
                p2 = rest + ([dict(t=''.join(bad), cx=547, cy=b['cy'] + 43)] if k else [])
                got, how = R.match_name(p2, c['held'])
                want = c['shown'] if c['shown'] in c['held'] else None     # misclick: shown card is not held
                cnt['right' if got == want and got else 'refused' if got is None else 'WRONG'] += 1
                if got and got != want: print('  WRONG', mode, truth, ''.join(bad), c['held'], how)
        R.REF_DESC = saved
        res[(mode, 'with desc' if use_desc else 'title only')] = dict(cnt)
for k, v in res.items(): print(k, v)
sys.exit(1 if any(v.get('WRONG') for v in res.values()) or t3.get('right', 0) < len(pops) - 3 else 0)
