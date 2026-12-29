import unittest

import evaluate_roles as roles


class RoleTests(unittest.TestCase):
    def test_same_decks_for_both_strategies(self):
        a, b = (roles.Trial('阿芙 III', 1, es) for es in (False, True))
        for trial in (a, b):
            trial.hands = []
            trial.decide = lambda cards, st, need, t=trial: (t.hands.append(cards), ('play', [1], None))[1]
            trial.round(1, 14, 10**9)
        self.assertEqual(a.hands, b.hands)

    def test_income(self):
        for role, plays, disc, money, gain in [('阿芙 III', 1, 2, 12, 3+1+2), ('边沁 III', 1, 2, 12, 3+1+2),
                                               ('阿芙 III', 0, 3, 0, 3), ('边沁 III', 0, 3, 50, 6)]:
            trial = roles.Trial(role, 1, False)
            trial.st.update(plays=plays, disc=disc)
            trial.money = money
            trial.income()
            self.assertEqual(trial.money, money + gain)

    def test_shop_layout_and_refresh_price(self):
        trial = roles.Trial('阿芙 III', 1, True)
        shop = trial.draw_shop()
        self.assertEqual([x['kind'] for x in shop[2:]], ['lager', 'seal'])
        trial.money = 20
        trial.refresh(0)
        trial.refresh(1)
        self.assertEqual(trial.money, 20 - 4 - 5)


if __name__ == '__main__':
    unittest.main()
