"""Knower rarity and natural appearance rates from every real shop screen we have (offline, read-only).

Sources (fresh screens only: the first screen of a shop visit and each reroll; screens re-read after a purchase
are the same screen and are not counted again):
  data/shop_screens.csv      historical auto.log shops (old + v6 era), 251 fresh screens, names + slot kinds
  live/data/live_screens.csv 6 live 阿芙 III runs (2026-12-16), first + reroll screens, with the held lineup
  live/data/live_instances.csv / data/fulltext_items.csv   rarity, edition and 宿命 per instance (full OCR text)
Rarity of a name comes from shop_params.json (66 names, 0 names with conflicting rarity in the data).
Writes research/results/rarity_study.txt and rarity_names.csv. Every number is an observation or a test;
nothing here assumes how the game draws cards.
"""
import csv, json, math, os, sys
from collections import Counter, defaultdict
HERE = os.path.dirname(os.path.abspath(__file__))
P = json.load(open(os.path.join(HERE, 'shop_params.json'), encoding='utf8'))
RAR = {n: k['rarity'] for n, k in P['knowers'].items() if k['rarity'] in ('普通', '罕见', '稀有', '至高')}
ORDER = ['普通', '罕见', '稀有', '至高']
CORE = ['双射之冠', '饱和集', '苦修']
out = []


def say(*a):
    s = ' '.join(str(x) for x in a); print(s); out.append(s)


def wilson(k, n, z=1.96):
    if not n: return (0, 0)
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n); h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)


def chi2_sf(x, k):
    """Survival function of chi-square with k dof (series for the regularized gamma)."""
    if x <= 0: return 1.0
    a = k / 2; t = x / 2
    s = term = 1 / a; n = 1
    while term > 1e-12 * s and n < 1000:
        term *= t / (a + n); s += term; n += 1
    return max(0.0, 1 - math.exp(-t + a * math.log(t) - math.lgamma(a)) * s)


def chi2(obs, exp):
    x = sum((o - e) ** 2 / e for o, e in zip(obs, exp) if e > 0)
    return x, chi2_sf(x, len([e for e in exp if e > 0]) - 1)


# ---------------- screens ----------------
screens = []   # dict(src, round, reroll_index, knowers=[names], held=set or None)
for r in csv.DictReader(open(os.path.join(HERE, 'data/shop_screens.csv'), encoding='utf-8-sig')):
    names = r['items'].split('|'); kinds = r['kinds'].split('|')
    ks = [n for n, k in zip(names, kinds) if k == 'k']
    rnd = int(r['round_won']) if r['round_won'].isdigit() else None
    screens.append(dict(src='log_' + r['era'], round=rnd, reroll=r['kind'] == 'reroll', knowers=ks, held=None,
                        visit=(r['game'], r['visit'].split('-')[0] if r['visit'] else r['line'])))
seen_live = set()
for r in csv.DictReader(open(os.path.join(HERE, 'live/data/live_screens.csv'), encoding='utf-8-sig')):
    if r['type'] not in ('first', 'reroll'):
        continue
    names = r['names'].split('|'); kinds = r['kinds'].split('|')
    ks = [n for n, k in zip(names, kinds) if k in ('k', 'knower')]
    key = (r['run'], r['round'], r['epoch'], r['names'])
    if key in seen_live:          # run 1 round 1 seq 7 and 11 are the same screen read twice
        continue
    seen_live.add(key)
    screens.append(dict(src='live', round=int(r['round']), reroll=r['type'] == 'reroll', knowers=ks,
                        held=set(filter(None, r['held'].split('|'))), visit=(r['run'], r['round'])))
unknown = Counter(n for s in screens for n in s['knowers'] if n not in RAR)
say('# 知情者稀有度与自然出现率（真实商店）')
say(f'新屏幕 {len(screens)}：', dict(Counter(s['src'] for s in screens)), '| 其中刷新屏', sum(s['reroll'] for s in screens))
say('知情者格子', sum(len(s['knowers']) for s in screens), '| 无稀有度记录的名字', dict(unknown))
S = len(screens); K = sum(len(s['knowers']) for s in screens)

# ---------------- catalog and per-card rates ----------------
cat = Counter(RAR.values())
app = Counter(RAR[n] for s in screens for n in s['knowers'] if n in RAR)
names_seen = defaultdict(set)
for s in screens:
    for n in s['knowers']:
        if n in RAR: names_seen[RAR[n]].add(n)
say('\n## 1. 种类数 vs 单卡出现率（每屏）')
say('| 稀有度 | 已知种类 | 在这些屏幕出现过的种类 | 出现次数 | 占知情者格 | 单卡每屏出现率 | 95% 区间 |')
say('|---|---|---|---|---|---|---|')
for r in ORDER:
    k = app[r]; per = k / cat[r] / S
    lo, hi = wilson(k, S * cat[r])
    say(f'| {r} | {cat[r]} | {len(names_seen[r])} | {k} | {k / K:.1%} | {per:.4f} | {lo:.4f}–{hi:.4f} |')
tot = sum(app[r] for r in ORDER)
x, p = chi2([app[r] for r in ORDER], [tot * cat[r] / sum(cat.values()) for r in ORDER])
say(f'检验"每张卡同权重"（稀有度份额 ∝ 种类数）：chi2={x:.1f}, p={p:.2g}')
rate = {r: app[r] / cat[r] for r in ORDER}
say('相对单卡权重（普通=1）：', {r: round(rate[r] / rate['普通'], 2) for r in ORDER})

# within-rarity uniformity
say('\n## 2. 同一稀有度内是否均匀（按名字）')
per_name = Counter(n for s in screens for n in s['knowers'] if n in RAR)
for r in ORDER:
    ns = [n for n in RAR if RAR[n] == r]
    obs = [per_name[n] for n in ns]
    if sum(obs) < 10: say(r, '样本不足'); continue
    x, p = chi2(obs, [sum(obs) / len(ns)] * len(ns))
    say(f'{r}: {len(ns)} 种 {sum(obs)} 次，最多 {max(obs)} 最少 {min(obs)}，均匀检验 chi2={x:.1f} p={p:.2g}'
        + ('（期望每种<5 次，检验力弱）' if sum(obs) / len(ns) < 5 else ''))
with open(os.path.join(HERE, 'results/rarity_names.csv'), 'w', newline='', encoding='utf-8-sig') as f:
    w = csv.writer(f); w.writerow(['名字', '稀有度', '基础价', '出现次数', '每屏出现率', '95%下限', '95%上限'])
    for n in sorted(RAR, key=lambda n: (ORDER.index(RAR[n]), -per_name[n])):
        lo, hi = wilson(per_name[n], S)
        w.writerow([n, RAR[n], P['knowers'][n]['base'], per_name[n], round(per_name[n] / S, 4), round(lo, 4), round(hi, 4)])

# ---------------- round and reroll effects ----------------
say('\n## 3. 回合与刷新的影响（稀有度份额）')
def share(group):
    c = Counter(RAR[n] for s in group for n in s['knowers'] if n in RAR); t = sum(c.values())
    return c, t
buckets = [('第1–3回合后', lambda r: r is not None and r <= 3), ('第4–7回合后', lambda r: r is not None and 4 <= r <= 7),
           ('第8回合以后', lambda r: r is not None and r >= 8)]
table = []
for label, f in buckets:
    c, t = share([s for s in screens if f(s['round'])])
    table.append([c[r] for r in ORDER])
    say(label, f'{t} 张：', ' '.join(f'{r} {c[r] / t:.0%}' for r in ORDER) if t else '无')
def contingency(rows):
    tot = sum(map(sum, rows)); cols = [sum(c) for c in zip(*rows)]
    x = sum((rows[i][j] - sum(rows[i]) * cols[j] / tot) ** 2 / (sum(rows[i]) * cols[j] / tot)
            for i in range(len(rows)) for j in range(len(cols)) if cols[j] and sum(rows[i]))
    dof = (len([r for r in rows if sum(r)]) - 1) * (len([c for c in cols if c]) - 1)
    return x, chi2_sf(x, dof), dof
x, p, d = contingency(table)
say(f'回合 × 稀有度 独立性检验 chi2={x:.1f} dof={d} p={p:.2g}')
common_early = [sum(1 for n in s['knowers'] if RAR.get(n) == '普通') for s in screens if s['round'] and s['round'] <= 3]
rows = []
for label, f in [('首屏', lambda s: not s['reroll']), ('刷新屏', lambda s: s['reroll'])]:
    c, t = share([s for s in screens if f(s)]); rows.append([c[r] for r in ORDER])
    say(label, f'{t} 张：', ' '.join(f'{r} {c[r] / t:.0%}' for r in ORDER))
x, p, d = contingency(rows)
say(f'首屏/刷新 × 稀有度 检验 chi2={x:.1f} dof={d} p={p:.2g}')
kslots = defaultdict(list)
for s in screens:
    kslots[s['reroll']].append(len(s['knowers']))
say('每屏知情者数：首屏', round(sum(kslots[False]) / len(kslots[False]), 3), '刷新屏', round(sum(kslots[True]) / len(kslots[True]), 3))

# ---------------- owned exclusion ----------------
say('\n## 4. 已持有的卡是否会再出现（仅实机有持有记录）')
live = [s for s in screens if s['held'] is not None]
again = sum(1 for s in live for n in s['knowers'] if n in s['held'])
say(f'实机 {len(live)} 屏、{sum(len(s["knowers"]) for s in live)} 张知情者，其中已持有的名字 {again} 次')
avg_held = sum(len(s['held']) for s in live) / len(live)
p_none = (1 - avg_held / sum(cat.values())) ** sum(len(s['knowers']) for s in live)
say(f'若不排除已持有：平均持有 {avg_held:.1f} 张，按单卡均匀估计全不重复的概率约 {p_none:.3f}')
W = sum(cat[r] * rate[r] / rate['普通'] for r in ORDER); h = avg_held
per_card = (1 / (W - h)) / (1 / W) - 1
rarity_first = (1 / (cat['普通'] - h)) / (1 / cat['普通']) - 1
say(f'两种机制只在排除已持有卡后"份额流向哪里"不同。以持有 {h:.1f} 张普通卡为例，某张未持有普通卡的每格出现率：'
    f'按单卡权重抽 +{per_card:.1%}，先抽稀有度再抽名字 +{rarity_first:.1%}，两者只差 {rarity_first - per_card:.1%}（相对值），'
    f'要分辨需要数千屏，现有 323 屏做不到。')

# ---------------- edition / fated × rarity ----------------
say('\n## 5. 稀有度与属性 / 宿命（完整文字识别的实例）')
inst = []
for r in csv.DictReader(open(os.path.join(HERE, 'live/data/live_instances.csv'), encoding='utf-8-sig')):
    if r['kind'] == 'knower' and r['rarity'] in ORDER:
        inst.append((r['rarity'], r['edition'] if r['edition'] not in ('', 'none') else 'none', int(r['fated'] or 0)))
for r in csv.DictReader(open(os.path.join(HERE, 'data/fulltext_items.csv'), encoding='utf-8-sig')):
    if r['type'] == 'knower' and r['kind'] in ('first', 'reroll') and r['rarity'] in ORDER:
        inst.append((r['rarity'], r['edition'] if r['edition'] not in ('', 'none') else 'none', int(r['fated'] or 0)))
say('实例', len(inst))
ed_rows = [[sum(1 for a, e, f in inst if a == r and e != 'none'), sum(1 for a, e, f in inst if a == r and e == 'none')] for r in ORDER]
fa_rows = [[sum(1 for a, e, f in inst if a == r and f), sum(1 for a, e, f in inst if a == r and not f)] for r in ORDER]
for r, e, f in zip(ORDER, ed_rows, fa_rows):
    n = sum(e)
    say(f'{r}: {n} 张，带属性 {e[0]}（{e[0] / n:.0%}），宿命 {f[0]}（{f[0] / n:.0%}）' if n else f'{r}: 0')
x, p, d = contingency(ed_rows); say(f'稀有度 × 有无属性 chi2={x:.1f} dof={d} p={p:.2g}（期望格数小，仅作参考）')
x, p, d = contingency(fa_rows); say(f'稀有度 × 宿命 chi2={x:.1f} dof={d} p={p:.2g}（期望格数小，仅作参考）')

# ---------------- core cards ----------------
say('\n## 6. 核心卡自然出现率（每屏，至少出现在一个知情者格）')
for n in CORE:
    k = sum(n in s['knowers'] for s in screens); lo, hi = wilson(k, S)
    k3 = sum(n in s['knowers'] for s in screens if s['round'] and s['round'] <= 3)
    S3 = sum(1 for s in screens if s['round'] and s['round'] <= 3)
    say(f'{n}（{RAR[n]}，基础价 {P["knowers"][n]["base"]}）：{k}/{S} = {k / S:.3f}（95% {lo:.3f}–{hi:.3f}）；'
        f'前三回合后的商店 {k3}/{S3}')
either = sum(bool({'双射之冠', '饱和集'} & set(s['knowers'])) for s in screens); lo, hi = wilson(either, S)
say(f'双射之冠或饱和集：{either}/{S} = {either / S:.3f}（95% {lo:.3f}–{hi:.3f}）')
open(os.path.join(HERE, 'results/rarity_study.txt'), 'w', encoding='utf8').write('\n'.join(out) + '\n')
