"""Causal experiments on growth knowers (offline). Options are appended to an experiments.py arm after '#':

  value_h6r25+thrift_cap#inj=双射之冠@2            inject 双射之冠 into the top-left slot of the FIRST screen of the shop
                                                  after round 2 (base price 5, no edition), and force-buy it
  ...#inj=双射之冠@2:8:恐惧                        same, price 8, edition 恐惧 (or 狡猾 / 愉悦 / 宿命)
  ...#ban=双射之冠,饱和集                          never buy these (natural appearance)
  ...#force=双射之冠                               always buy these when seen and affordable (swap if full)
  ...#nogrow=双射之冠                              growth disabled: per-hand effect kept, never accumulates
                                                  (双射之冠 then behaves like 双子之冠); valuation knows it
  ...#coin=4:5                                    +5 coins at the shop after round 4 (exchange rate coins -> wins)
Several options: '#a=..;b=..'.

Injection = mechanism experiment (the card is put there by hand). It is reported separately from natural-shop
results. Same seed => same deck streams per round and same shop stream per round in every arm.
"""
from collections import Counter
GROWERS = ('双射之冠', '饱和集', '苦修')
import json as _json, os as _os
# measured base prices (shop_params.json: 双射之冠 5, 饱和集 5, 苦修 8). Until 2026-12-16 this said 5/7/10 (taken from
# cards.json, which can include a surcharge) - the 饱和集 and 苦修 arms of growth_e1 were rerun with the fix.
BASE_PRICE = {n: k['base'] for n, k in _json.load(open(_os.path.join(_os.path.dirname(__file__), 'shop_params.json'),
                                                         encoding='utf8'))['knowers'].items()}
SURCHARGE = {'恐惧': 2, '狡猾': 3, '愉悦': 5}


def parse(spec):
    out = {}
    for part in filter(None, spec.split(';')):
        k, _, v = part.partition('=')
        if k == 'inj':
            name, _, rest = v.partition('@')
            bits = rest.split(':')
            r = int(bits[0])
            ed = bits[2] if len(bits) > 2 else ''
            price = int(bits[1]) if len(bits) > 1 and bits[1] else BASE_PRICE.get(name, 5) + SURCHARGE.get(ed, 0)
            out.setdefault('inj', []).append((name, r, price, ed))
        elif k in ('ban', 'force', 'nogrow'):
            out[k] = set(v.split(','))
        elif k == 'seek':
            # seek=W:FLOOR:RR[:RR2[:MODE]]  in rounds <= W, up to RR rerolls per shop while money-cost >= FLOOR.
            #   MODE any  (default): stop once any core card is held
            #   MODE ss   : keep seeking until 双射之冠 is held, even with 饱和集
            #   MODE both : RR rerolls with no core card, RR2 with one, stop with both
            bits = v.split(':')
            w, fl, rr = (int(x) for x in bits[:3])
            rr2 = int(bits[3]) if len(bits) > 3 and bits[3] else 0
            mode = bits[4] if len(bits) > 4 else 'any'
            out['seek'] = (w, fl, rr, rr2, mode)
        elif k == 'core':     # which cards count as core for seek/force (default 双射之冠,饱和集)
            out['core'] = set(v.split(','))
        elif k == 'log':
            out['log'] = True
        elif k == 'coin':
            r, _, c = v.partition(':')
            out.setdefault('coin', []).append((int(r), int(c)))
    return out


class GrowthExp:
    """Mixin placed before value_policy.ValueTrial."""
    gx = {}

    def draw_shop(self):
        shop = super().draw_shop()
        if self.gx.get('log') or self.gx.get('seek'):
            core = self.gx.get('core', {'双射之冠', '饱和集'})
            held = {k['name'] for k in self.st['knowers']}
            for it in shop:
                if it and it['name'] in core and it['name'] not in held:
                    # (round, money before buying, name, price): appear / affordable is derived from this
                    self.__dict__.setdefault('screen_log', []).append((self.rnd, self.money, it['name'], it['price']))
            self.__dict__.setdefault('screens_seen', Counter())[self.rnd] += 1
        if getattr(self, '_gx_round', None) != self.rnd:
            self._gx_round = self.rnd
            used = 0
            for name, r, price, ed in self.gx.get('inj', ()):
                if r == self.rnd and name not in self.st['owned']:
                    desc = {'恐惧': '恐惧：传闻+50', '狡猾': '狡猾：可信度+10', '愉悦': '愉悦：可信度x1.5',
                            '宿命': '宿命 无法卖出'}.get(ed, '')
                    shop[used] = dict(name=name, price=price, desc=desc)   # top-left, then top-right
                    used += 1
                    self.gx.setdefault('_forced', set()).add(name)
        return shop

    def shop(self):
        seek = self.gx.get('seek')
        saved = None
        if seek:
            core = self.gx.get('core', {'双射之冠', '饱和集'})
            self.gx['force'] = core
            w, fl, rr, rr2, mode = seek
            have = core & {k['name'] for k in self.st['knowers']}
            if mode == 'ss':
                budget = rr if '双射之冠' not in have else 0
            elif mode == 'both':
                budget = rr if not have else (rr2 if len(have) < len(core) else 0)
            else:
                budget = rr if not have else 0
            if self.rnd <= w and budget:
                saved = (self.p['rmax'], self.p['reserve'])
                self.p['rmax'], self.p['reserve'] = budget, fl
        try:
            return self._shop_inner()
        finally:
            if saved:
                self.p['rmax'], self.p['reserve'] = saved

    def _shop_inner(self):
        for r, c in self.gx.get('coin', ()):
            if r == self.rnd:
                self.money += c
        res = super().shop()
        off = self.gx.get('nogrow', set())
        for k in self.st['knowers']:
            if k['name'] in off:
                k['static'] = True
        return res

    def candidates(self, shop):
        ban = self.gx.get('ban', set())
        for c in super().candidates(shop):
            if shop[c[1]]['name'] not in ban:
                yield c

    def score_action(self, base, kind, slot, new_st, cost, uses_slot, shop):
        sc, gain = super().score_action(base, kind, slot, new_st, cost, uses_slot, shop)
        name = shop[slot]['name']
        if name in self.gx.get('nogrow', set()):
            new_st = dict(new_st, knowers=[dict(k, static=True) if k['name'] == name else k for k in new_st['knowers']])
            sc, gain = super().score_action(base, kind, slot, new_st, cost, uses_slot, shop)
        if name in self.gx.get('force', set()) or name in self.gx.get('_forced', set()):
            sc = 1e6 + sc          # bought first; among swaps, the least harmful one
        return sc, gain

    def round(self, rnd, total, opp):
        off = self.gx.get('nogrow', set())
        for k in self.st['knowers']:
            if k['name'] in off:
                k['static'] = True       # keeps its per-hand effect (+8 on pair hands etc.), never accumulates
        return super().round(rnd, total, opp)
