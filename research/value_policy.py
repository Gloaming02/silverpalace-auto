"""Offline purchase policy that values every shop action by its effect on upcoming targets. Not used by the bot.

Information used: the current shop screen, held cards, money, levels, round number and the target curve (shown in
the game). Score estimates use independent probe hands from a fixed RNG, never the simulator's future deck or shops.

Per shop step, every affordable action is scored:
    gain  = V(state after) - V(state now)
    V     = sum_j w_j * mean_i min(S_ij / T_{r+j}, 1)     (capped coverage of the next H targets)
    score = gain - lam(left) * net_cost - mu * lost_interest - slot_penalty
Actions: buy a lager (permanent level), buy a modeled knower into a free slot, swap (sell a non-宿命 knower for
floor(paid/2) when sell=True, then buy), reroll (when nothing scores > 0 and the reserve allows).
Growth knowers (双射之冠, 饱和集, 苦修) are valued with projected growth for later horizons; 白银生长 by its income.
Knowers that advise.evaluate does not model are never bought (their effect is unknown to the simulator).
"""
import random
from functools import lru_cache
import advise, market
import evaluate_mc as mc
import evaluate_scenarios as scen
import simulate

MODELED = set('储君之冠 偶合之冠 首秀 上流阶层 加冕 金月之冠 霜雪之冠 血蔷之冠 长风之冠 奇数至上 偶数至上 安可 穷途之冠 '
              '节俭 同谋 双子之冠 双射之冠 孪生之冠 默契之冠 二进之冠 同乐之冠 镜中之冠 血亲之冠 亲与爱 顺与从 流淌之冠 '
              '承继之冠 最后一战 饱和集 弃子之冠 互斥集 辐射 同盟 跳跃 苦修 特权 白银生长'.split())
IDS = {'穷途之冠': 'qiongtu', '同盟': 'alliance', '辐射': 'radiate', '苦修': 'kuxiu'}
GROWTH = {'双射之冠': ('red', 8 * 1.5), '饱和集': ('red', 4 * 1.0), '苦修': ('mult', .3 * .5)}

BASE = dict(lam=.01, mu=.004, sigma=.02, reserve=15, rmax=2, horizon=3, weights=(1, .5, .25), rounds=16,
            sell=True, refund=.5, late_spend=True, buy_lagers=True,
            # 2026-12-16 review fixes (defaults = old behaviour):
            #  probe_disc 'full': probes see hand+2 cards AND get the unused-discard bonus of all discards (double
            #             count); 'consistent': the 2 extra cards cost discards, so the bonus uses max_disc-1
            #  silver_fix: selling 白银生长 in a swap gives up its future income (was only credited on buying)
            #  metric 'capped': mean of min(score/target, 1) (near misses look like passes); 'mix': half the
            #             capped progress, half the probe pass rate
            probe_disc='full', silver_fix=False, metric='capped')
POLICIES = {
    'value': dict(BASE),
    'value_nosell': dict(BASE, sell=False),
    'value_refund0': dict(BASE, refund=0.0),
    'value_lam005': dict(BASE, lam=.005),
    'value_lam02': dict(BASE, lam=.02),
    'value_res10': dict(BASE, reserve=10),
    'value_res25': dict(BASE, reserve=25),
    'value_noreroll': dict(BASE, rmax=0),
    'value_h1': dict(BASE, horizon=1, weights=(1,)),
    # longer look-ahead: scaling cards only pay off against later, larger targets
    'value_h6': dict(BASE, horizon=6, weights=(1, .8, .6, .5, .4, .3)),
    'value_h6r25': dict(BASE, horizon=6, weights=(1, .8, .6, .5, .4, .3), reserve=25),
    'value_hall': dict(BASE, horizon=14, weights=tuple(.85 ** j for j in range(14))),
    'value_hall_r25': dict(BASE, horizon=14, weights=tuple(.85 ** j for j in range(14)), reserve=25),
    # "buy aggressively early" (user idea 2026-12-16): low money cost, small reserve, interest nearly ignored
    'value_h6_aggr': dict(BASE, horizon=6, weights=(1, .8, .6, .5, .4, .3), lam=.003, mu=.001, reserve=5),
    'value_h6r25_danger': dict(BASE, horizon=6, weights=(1, .8, .6, .5, .4, .3), reserve=25, danger=.9, danger_rmax=4),
    'value_h6_aggr_danger': dict(BASE, horizon=6, weights=(1, .8, .6, .5, .4, .3), lam=.003, mu=.001, reserve=5,
                                 danger=.9, danger_rmax=4),
    'value_h6r25_nolager': dict(BASE, horizon=6, weights=(1, .8, .6, .5, .4, .3), reserve=25, buy_lagers=False),
    'value_h6r25_fix': dict(BASE, horizon=6, weights=(1, .8, .6, .5, .4, .3), reserve=25,
                            probe_disc='consistent', silver_fix=True),
    'value_h6r25_fixmix': dict(BASE, horizon=6, weights=(1, .8, .6, .5, .4, .3), reserve=25,
                               probe_disc='consistent', silver_fix=True, metric='mix', rounds=32),
    'value_h6r25_nosell': dict(BASE, horizon=6, weights=(1, .8, .6, .5, .4, .3), reserve=25, sell=False),
    'value_h6r25_mix': dict(BASE, horizon=6, weights=(1, .8, .6, .5, .4, .3), reserve=25, metric='mix', rounds=32),
    'value_h6_aggr0': dict(BASE, horizon=6, weights=(1, .8, .6, .5, .4, .3), lam=0, mu=0, reserve=0),
}


@lru_cache(maxsize=64)
def probe_hands(hand_size, plays, discards, rounds, no_face=False):
    deck = mc.unseen([], {'no_face': no_face})
    rng = random.Random('value-policy-probes-v1')
    size = min(len(deck), hand_size + min(2, discards))
    return tuple(tuple(sorted(rng.sample(deck, size), key=mc.order)) for _ in range(rounds * plays))


def knower_key(st):
    return tuple((k['name'], k.get('red', 0), k.get('blue', 0), k.get('mult', 1), k.get('joy', 1)) for k in st['knowers'])


class ValueTrial(scen.Trial):
    def configure(self, **kw):
        self.p = dict(BASE, **kw)
        self.events_log = []
        self._cache = {}

    # ---------------- valuation ----------------
    def hand_size_of(self, st):
        return self.cfg.hand + sum(k['name'] == '特权' for k in st['knowers'])

    def round_scores(self, st):
        key = (knower_key(st), tuple(sorted((h, tuple(v)) for h, v in st['levels'].items())), self.p['probe_disc'])
        if key in self._cache:
            return self._cache[key]
        plays = st['max_plays']
        hands = probe_hands(self.hand_size_of(st), plays, st['max_disc'], self.p['rounds'], st.get('no_face', False))
        owned = {k['name'] for k in st['knowers']}
        out, s = [], 0
        for i, h in enumerate(hands, 1):
            state = dict(st, last_play=(i % plays == 0))
            d = st['max_disc'] if self.p['probe_disc'] == 'full' else max(0, st['max_disc'] - 1)
            s += max(advise.evaluate(c, state, discards=d)['分数'] for c in mc.proposals(h, owned))
            if i % plays == 0:
                out.append(s); s = 0
        self._cache[key] = out
        return out

    def project(self, st, j):
        if not j or not any(k['name'] in GROWTH and not k.get('static') for k in st['knowers']):
            return st
        ks = []
        for k in st['knowers']:
            k = dict(k)
            if k['name'] in GROWTH and not k.get('static'):
                field, step = GROWTH[k['name']]
                if self.p.get('growth') == 'dynamic' and k['name'] in ('双射之冠', '饱和集'):
                    step = self.growth_rate(st, k['name'])   # st here is the unprojected lineup
                k[field] = k.get(field, 1 if field == 'mult' else 0) + step * j
            ks.append(k)
        return dict(st, knowers=ks)

    def growth_rate(self, st, name):
        """F (dynamic build): growth per round = step x plays x share of probe hands whose best play triggers it,
        measured with THIS lineup and levels (so a pair lager speeds up 双射之冠, a straight/flush build 饱和集)."""
        key = ('rate', name, knower_key(st), tuple(sorted((h, tuple(v)) for h, v in st['levels'].items())))
        if key in self._cache:
            return self._cache[key]
        plays = st['max_plays']
        hands = probe_hands(self.hand_size_of(st), plays, st['max_disc'], self.p['rounds'], st.get('no_face', False))
        owned = {k['name'] for k in st['knowers']}
        hit = 0
        for i, h in enumerate(hands, 1):
            state = dict(st, last_play=(i % plays == 0))
            b = max((advise.evaluate(c, state, discards=st['max_disc']) for c in mc.proposals(h, owned)),
                    key=lambda r: r['分数'])
            hit += (b['牌型'] in ('成对', '双发', '三方', '三二互证', '四家族')) if name == '双射之冠' else (len(b['计分牌']) == 5)
        rate = (8 if name == '双射之冠' else 4) * plays * hit / len(hands)
        self._cache[key] = rate
        return rate

    def value(self, st):
        targets = self.cfg.targets; nxt = self.rnd  # index of the next round's target
        v = 0.0
        for j, w in enumerate(self.p['weights'][:self.p['horizon']]):
            if nxt + j >= len(targets):
                break
            scores = self.round_scores(self.project(st, j))
            t = targets[nxt + j]
            capped = sum(min(s / t, 1.0) for s in scores) / len(scores)
            if self.p['metric'] == 'mix':
                capped = .5 * capped + .5 * sum(s >= t for s in scores) / len(scores)
            v += w * capped
        return v

    def coverage(self, st, j):
        """Mean fraction of target rnd+j a round reaches with this lineup (probe hands, no future info)."""
        t = self.cfg.targets[self.rnd + j]
        scores = self.round_scores(self.project(st, j))
        return sum(min(x / t, 1.0) for x in scores) / len(scores)

    # ---------------- actions ----------------
    def rec_for(self, item):
        n = item['name']; desc = item.get('desc', '')
        rec = dict(id=IDS.get(n, 'named'), name=n, paid=item['price'], fated='宿命' in desc)
        if '恐惧' in desc: rec['blue'] = 50
        if '狡猾' in desc: rec['red'] = 10
        if '愉悦' in desc or '怵悦' in desc: rec['joy'] = 1.5
        return rec

    def refund(self, k):
        if not self.p['sell'] or k.get('fated') or not isinstance(k.get('paid'), int):
            return None
        return int(k['paid'] * self.p['refund'])

    def candidates(self, shop):
        st = self.st; held = {k['name'] for k in st['knowers']}
        free = st['slots'] - len(st['knowers'])
        for slot, item in enumerate(shop):
            if not item:
                continue
            n = item['name']
            if n in market.LAGER and self.p['buy_lagers']:
                h, b, r = market.LAGER[n]; a, c = st['levels'].get(h, advise.BASE[h])
                yield ('buy', slot, None, dict(st, levels=dict(st['levels'], **{h: [a + b, c + r]})), item['price'], 0)
            elif n in MODELED and n not in held:
                if st.get('no_face') and n in ('加冕', '上流阶层', '首秀', '安可'):
                    continue
                rec = self.rec_for(item)
                if free > 0:
                    yield ('buy', slot, None, dict(st, knowers=st['knowers'] + [rec]), item['price'], 1)
                else:
                    for i, k in enumerate(st['knowers']):
                        credit = self.refund(k)
                        if credit is None:
                            continue
                        after = [x for j, x in enumerate(st['knowers']) if j != i] + [rec]
                        yield ('swap', slot, i, dict(st, knowers=after), item['price'] - credit, 0)

    def score_action(self, base, kind, slot, new_st, cost, uses_slot, shop):
        p = self.p; left = len(self.cfg.targets) - self.rnd
        gain = self.value(new_st) - base
        name = shop[slot]['name']
        if name == '白银生长':
            gain += 4 * max(0, left - 1) * p['lam'] * (left > 2)  # income, priced in coins
        if p['silver_fix'] and kind == 'swap' and slot is not None and self._swap_sells == '白银生长':
            gain -= 4 * max(0, left - 1) * p['lam'] * (left > 2)
        last = left == 1 and p['late_spend']
        lam = 0.0 if last else p['lam'] * min(left, 8) / 8
        m = self.money
        lost_interest = min(5, m // 5) - min(5, max(0, m - cost) // 5)
        pen = 0.0 if last else p['mu'] * lost_interest
        free = self.st['slots'] - len(self.st['knowers'])
        if uses_slot and not last:
            pen += p['sigma'] / max(free, 1)
        return gain - lam * cost - pen, gain

    def shop(self):
        self.rng = self.stream('shop')
        self._cache = {}
        st = self.st; shop = self.draw_shop(); rerolls = 0
        left = len(self.cfg.targets) - self.rnd
        # "danger" (user idea 2026-12-16): if the current lineup is not projected to cover the next target(s),
        # drop the reserve and allow more rerolls to dig for a key knower instead of sitting on interest.
        rmax, reserve_p = self.p['rmax'], self.p['reserve']
        if self.p.get('danger') and self.rnd < len(self.cfg.targets):
            cov = min(self.coverage(st, j) for j in range(self.p.get('danger_look', 2)) if self.rnd + j < len(self.cfg.targets))
            if cov < self.p['danger']:
                rmax, reserve_p = self.p.get('danger_rmax', 4), 0
                self.events_log.append((self.rnd, 'danger', '', round(cov, 3), None, 0))
        for _ in range(12):
            base = self.value(st)
            best = None
            for kind, slot, i, new_st, cost, uses in self.candidates(shop):
                if cost > self.money:  # a swap sells first, so the refund counts toward the price
                    continue
                self._swap_sells = st['knowers'][i]['name'] if kind == 'swap' else None
                sc, gain = self.score_action(base, kind, slot, new_st, cost, uses, shop)
                if sc > 0 and (best is None or sc > best[0]):
                    best = (sc, kind, slot, i, new_st, cost, gain)
            if best:
                sc, kind, slot, i, new_st, cost, gain = best
                item = shop[slot]
                sold = None
                if kind == 'swap':
                    sold = st['knowers'][i]['name']
                    st['owned'].remove(sold)
                self.money -= cost
                st['knowers'], st['levels'] = new_st['knowers'], new_st['levels']
                st['owned'].append(item['name'])
                shop[slot] = None
                self.events_log.append((self.rnd, kind, item['name'], item['price'], sold, round(gain, 3)))
                continue
            cost_r = self.cfg.reroll + getattr(self.cfg, 'reroll_step', 0) * rerolls
            room = st['slots'] > len(st['knowers']) or any(self.refund(k) is not None for k in st['knowers'])
            room = room or self.p.get('reroll_full', False)   # no-sell fix: a full lineup can still buy lagers
            reserve = 0 if left == 1 else reserve_p
            if rerolls < rmax and room and self.money - cost_r >= reserve and left >= 1:
                self.money -= cost_r; rerolls += 1
                shop = self.draw_shop()
                self.events_log.append((self.rnd, 'reroll', '', cost_r, None, 0))
                continue
            return
