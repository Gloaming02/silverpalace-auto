"""Structured shop generator calibrated from real logs (see SHOP_RESEARCH.md). Offline simulation only.

Layout, confirmed on 173/173 RapidOCR screens and 34 pixel-located afu2 scans:
  top-left, top-right : knower / lager / seal, drawn independently (default 65.9% / 18.2% / 15.9%)
  bottom-left         : always a lager (9 lagers, about uniform)
  bottom-right        : always a seal
A reroll costs 4, 5, 6 ... within one shop and replaces all four slots (bought slots included).
Held knowers are never offered (0 of 567 exposures, about 11.5 expected otherwise); no knower twice on one screen.
Knower price = base price per name + edition surcharge (恐惧 +2, 狡猾 +3, 愉悦 +5; 43/43 purchases).
Lagers cost 3 (76/76). Seal prices are fixed per seal.

Parameters with weak evidence (edition rate, 宿命 rate, rarity weights) are constructor arguments so experiments can
run sensitivity checks. Nothing here reads future decks or future shops.
"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
PARAMS = os.path.join(HERE, 'research', 'shop_params.json')
EDITION_TEXT = {'恐惧': '恐惧：传闻+50', '狡猾': '狡猾：可信度+10', '愉悦': '愉悦：可信度×1.5'}
LAGER_HAND = {'孤独拉格': '散证', '琥珀拉格': '成对', '双料拉格': '双发', '三花拉格': '三方', '同心拉格': '同族',
              '五月拉格': '连环', '烟熏拉格': '三二互证', '四彩拉格': '四家族', '完美拉格': '族中秘闻'}
RARITY_RATE = {'普通': 6.59, '罕见': 4.07, '稀有': 3.0, '至高': 4.5, '?': 3.11}  # appearances per name, 251 screens


_PARAMS = {}


def _load(path):
    """Read the parameter file once per process (experiments build many shops)."""
    if path not in _PARAMS:
        with open(path, encoding='utf-8') as f:
            _PARAMS[path] = json.load(f)
    return _PARAMS[path]


class StructuredShop:
    def __init__(self, params=PARAMS, *, top=None, weights='empirical', editions=None, fated=None,
                 exclude_owned=True, distinct=True, exclude=()):
        p = _load(params)
        self.top = top or p['top_types']
        self.editions = p['editions'] if editions is None else editions
        self.surcharge = p['surcharge']
        self.fated = p['fated'] if fated is None else fated
        self.exclude_owned, self.distinct = exclude_owned, distinct
        self.knowers = {n: k for n, k in p['knowers'].items() if n not in exclude}
        if weights == 'empirical':
            self.kw = {n: k['count'] + .5 for n, k in self.knowers.items()}
        elif weights == 'rarity':
            self.kw = {n: RARITY_RATE[k['rarity']] for n, k in self.knowers.items()}
        elif weights == 'uniform':
            self.kw = dict.fromkeys(self.knowers, 1.0)
        else:
            raise ValueError(weights)
        self.seals = {n: s for n, s in p['seals'].items()}
        self.lagers = list(LAGER_HAND)

    def __repr__(self):
        return f'StructuredShop(top={self.top}, editions={self.editions}, fated={self.fated})'

    # ---- items ----
    def lager(self, rng):
        n = rng.choice(self.lagers)
        return dict(name=n, price=3, desc=f'提升{LAGER_HAND[n]}等级', kind='lager')

    def seal(self, rng):
        names = list(self.seals)
        n = rng.choices(names, [self.seals[x]['count'] for x in names])[0]
        return dict(name=n, price=self.seals[n]['price'], desc='', kind='seal')

    def knower(self, rng, banned):
        names = [n for n in self.kw if n not in banned]
        if not names:
            return self.lager(rng)
        n = rng.choices(names, [self.kw[x] for x in names])[0]
        desc, price = '', self.knowers[n]['base']
        roll = rng.random()
        for ed, prob in self.editions.items():
            if roll < prob:
                desc += EDITION_TEXT[ed]; price += self.surcharge[ed]; break
            roll -= prob
        fated = rng.random() < self.fated
        if fated:
            desc += '宿命：无法卖出或摧毁'
        return dict(name=n, price=price, desc=desc, kind='knower', fated=fated)

    def draw(self, rng, st):
        banned = {k['name'] for k in st.get('knowers', [])} if self.exclude_owned else set()
        shop = []
        types, probs = zip(*self.top.items())
        for _ in range(2):
            t = rng.choices(types, probs)[0]
            if t == 'k':
                item = self.knower(rng, banned)
                if self.distinct:
                    banned = banned | {item['name']}
            elif t == 'l':
                item = self.lager(rng)
            else:
                item = self.seal(rng)
            shop.append(item)
        shop.append(self.lager(rng))
        shop.append(self.seal(rng))
        return shop
