"""Win rate per character, default strategy against E_s, on paired seeds. Offline only.

  python evaluate_roles.py --runs 300 --jobs 4 --out roles.csv

Both strategies are the ones the bot uses now. Each seed gives both the same decks and
the same first shop screen every round. Shops come from shop_model.py, whose layout,
prices and frequencies were fitted to real screens (mostly 阿芙 III).
"""
import argparse
import csv
from multiprocessing import Pool
import random

import advise
import es_play
import evaluate_mc as mc
import market
import shop_model
import simulate
import strategy
from es_value import MODELED, ValueShop

# plays, discards, hand, knower slots, starting clues.
# 阿芙 was checked in 10 live runs. 红蔷薇 VIII was reported by a player (#17).
# The others follow the rule text on the character page and are less certain.
ROLES = {
    '红蔷薇 VIII': dict(plays=4, disc=3, hand=8, slots=5, money=15),
    '阿芙 III': dict(plays=3, disc=3, hand=8, slots=6, money=5),
    '劳伦 III': dict(plays=4, disc=3, hand=8, slots=5, money=5, no_face=True),
    '边沁 III': dict(plays=4, disc=3, hand=8, slots=5, money=5, discard_income=True),
    '尔阁 III': dict(plays=4, disc=3, hand=10, slots=4, money=5),
    '库拉蒂 III': dict(plays=4, disc=3, hand=8, slots=5, money=5, moon_feather=True),
}
KNOWN = MODELED | set(market.LAGER)


class Trial(simulate.Run):
    def __init__(self, role, seed, enhanced):
        rules = ROLES[role]
        cfg = simulate.parser().parse_args([])
        cfg.targets = mc.TARGETS
        cfg.income, cfg.per_play, cfg.reroll = 3, 1, 4
        for key in ('plays', 'disc', 'hand', 'slots', 'money'):
            setattr(cfg, key, rules[key])
        cfg.moon_feather = rules.get('moon_feather', False)
        super().__init__(cfg, seed)
        self.seed, self.enhanced = seed, enhanced
        self.discard_income = rules.get('discard_income', False)
        self.st.update(no_face=rules.get('no_face', False), base_hand=cfg.hand)
        self.model = shop_model.StructuredShop()

    def round(self, rnd, total, opp):
        self.rnd = rnd
        self.rng = random.Random(f'{self.seed}/{rnd}/deck')
        self.st['money'] = self.money  # the bot reads its balance once per round
        return super().round(rnd, total, opp)

    def score_play(self, chosen):
        # The rules confirmed in the game, whichever strategy is playing.
        return advise.evaluate(chosen, dict(self.st, offline_eval=True), discards=self.st['disc'])

    def decide(self, cards, st, need):
        return (es_play.choose if self.enhanced else strategy.plan)(cards, st, need)

    def income(self):
        if not self.discard_income:
            return super().income()
        # 边沁: clues for unused plays and discards, no interest.
        self.money += (self.cfg.income + self.st['plays'] + self.st['disc']
                       + 4 * sum(k['name'] == '白银生长' for k in self.st['knowers']))

    def draw_shop(self):
        return self.model.draw(self.rng, self.st)

    def refresh(self, count):
        self.money -= self.cfg.reroll + count  # 4, 5, 6 ... within one shop
        market.record_refresh(self.st)
        return self.draw_shop()

    def take(self, item, rec):
        self.money -= item['price']
        self.st['owned'].append(item['name'])
        if rec:
            self.st['knowers'].append(rec)
        else:
            hand, blue, red = market.LAGER[item['name']]
            a, b = self.st['levels'].get(hand, advise.BASE[hand])
            self.st['levels'][hand] = [a + blue, b + red]

    def shop(self):
        self.rng = random.Random(f'{self.seed}/{self.rnd}/shop')
        (self.value_shop if self.enhanced else self.classic_shop)()

    def classic_shop(self):  # pilot.shop
        shop, count = self.draw_shop(), 0
        for turn in range(7):
            for w, _, x, y, rec in market.offers(self.st, simulate.screen(shop)):
                slot = simulate.SLOTS.index((x, y))
                if market.affordable(w, shop[slot]['price'], self.money, rec, True):
                    self.take(shop[slot], rec)
                    shop[slot] = None
                    break
            else:
                if not market.should_reroll(self.st, self.money, turn, refreshed=bool(count)):
                    return
                shop = self.refresh(count)
                count += 1

    def value_shop(self):  # es_shop.shop
        shop, count = self.draw_shop(), 0
        for _ in range(12):
            policy = ValueShop(self.st, self.money, self.rnd, self.cfg.targets)
            items = [x if x and x['name'] in KNOWN else None for x in shop]
            kind, slot, sold = policy.choose(items, count)
            if kind == 'leave':
                return
            if kind == 'reroll':
                shop = self.refresh(count)
                count += 1
                continue
            if kind == 'swap':
                self.money += policy.refund(self.st['knowers'].pop(sold))
            item = shop[slot]
            self.take(item, None if item['name'] in market.LAGER else policy.rec_for(item))
            shop[slot] = None


def play(task):
    role, seed = task
    return (role, seed, *(Trial(role, seed, es).play()['lost_at'] or 0 for es in (False, True)))


def wilson(wins, n, z=1.96):
    p = wins / n
    mid = (p + z*z/(2*n)) / (1 + z*z/n)
    half = z * (p*(1-p)/n + z*z/(4*n*n))**.5 / (1 + z*z/n)
    return f'{p:.1%} [{mid-half:.1%}, {mid+half:.1%}]'


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--runs', type=int, default=300)
    p.add_argument('--seed', type=int, default=0)
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--roles', nargs='+', choices=ROLES, default=list(ROLES))
    p.add_argument('--out', default='roles.csv')
    args = p.parse_args()
    tasks = [(r, s) for s in range(args.seed, args.seed+args.runs) for r in args.roles]
    rows = []
    with Pool(args.jobs) as pool, open(args.out, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        writer.writerow(('role', 'seed', 'classic_lost_round', 'es_lost_round'))  # 0 = cleared
        for row in pool.imap(play, tasks):
            writer.writerow(row)
            f.flush()
            rows.append(row)
    for role in args.roles:
        got = [r[2:] for r in rows if r[0] == role]
        n = len(got)
        print(role, f'{n} 局', '经典', wilson(sum(not a for a, _ in got), n),
              'E_s', wilson(sum(not b for _, b in got), n),
              '由负转胜', sum(bool(a) and not b for a, b in got),
              '由胜转负', sum(not a and bool(b) for a, b in got))


if __name__ == '__main__':
    main()
