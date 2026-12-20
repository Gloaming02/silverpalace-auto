"""Paired classic-policy trials. All arms actually draw the same two-suit deck."""
from collections import Counter
from multiprocessing import Pool
from statistics import mean

import random

import simulate
import strategy


class Trial(simulate.Run):
    def __init__(self, cfg, seed, arm):
        super().__init__(cfg, seed)
        self.st['focus_shop'] = arm in ('shop', 'both')
        self.arm = arm
        self.seed = seed
        self.actions = Counter()
        self.bonus = 0

    def round(self, rnd, total, opp):
        # Different reroll counts must never change later decks or first offers.
        self.rng = random.Random(f'{self.seed}/{rnd}/deck')
        return super().round(rnd, total, opp)

    def shop(self):
        self.rng = random.Random(f"{self.seed}/{self.st['cur_round']}/shop")
        super().shop()

    def decide(self, cards, st, need):
        # Only change the policy's information. The scoring engine always sees
        # the real suit distribution and the observed flush-with-pair bonus.
        view = dict(st, moon_feather=self.arm != 'original',
                    prefer_flush=self.arm in ('flush', 'both'))
        move = strategy.plan(cards, view, need)
        self.actions[move[0]] += 1
        return move

    def income(self):
        self.bonus += self.st['plays'] * self.cfg.per_play
        super().income()


def compare(args):
    cfg, seed = args
    rows = []
    for arm in ('original', 'adapted', 'flush', 'shop', 'both'):
        trial = Trial(cfg, seed, arm)
        try:
            result = trial.play()
        except ValueError as exc:
            if arm != 'original' or str(exc) != '五张相同点数未验证':
                raise
            # The four-suit model may sample a fifth copy of a rank. A live
            # deterministic retry on the same hand will fail again.
            result = dict(won=False, lost_at='invalid_draw')
            print('invalid_draw', seed, trial.st['cur_round'], flush=True)
        rows.append((result['won'], result['lost_at'], trial.actions['play'],
                     trial.actions['discard'], trial.bonus))
    return rows


if __name__ == '__main__':
    parser = simulate.parser()
    parser.set_defaults(moon_feather=True, slots=5, money=5, income=3, reroll=4)
    cfg = parser.parse_args()
    print(cfg, flush=True)
    with Pool(cfg.jobs) as pool:
        rows = pool.map(compare, [(cfg, cfg.seed+i) for i in range(cfg.runs)], chunksize=2)
    for name, results in zip(('original', 'adapted', 'flush', 'shop', 'both'), zip(*rows)):
        wins, losses, plays, discards, bonus = zip(*results)
        print(name, sum(wins), len(rows), 'plays/discards/bonus',
              *(round(mean(column), 2) for column in (plays, discards, bonus)),
              'losses', Counter(x for x in losses if x))
    print('wins by arm', Counter(tuple(int(arm[0]) for arm in row) for row in rows))
