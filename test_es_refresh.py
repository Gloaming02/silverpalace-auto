import unittest
from unittest.mock import patch
from es_value import ValueShop, TARGETS
import es_shop


class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.st = dict(knowers=[], slots=6, max_plays=3, max_disc=3, levels={})

    def decide(self, rnd, money, count, score=50000):
        policy = ValueShop(self.st, money, rnd, TARGETS)
        with patch.object(policy, 'round_scores', return_value=[score]*16):
            return policy.choose([], count)[0]

    def test_erge_and_afu(self):
        self.assertEqual(self.decide(11, 27, 1), 'reroll')
        self.assertEqual(self.decide(13, 13, 2), 'reroll')
        self.assertEqual(self.decide(13, 7, 3), 'leave')

    def test_early_savings_and_emergency(self):
        self.assertEqual(self.decide(3, 14, 0), 'leave')
        self.assertEqual(self.decide(3, 14, 0, 800), 'reroll')
        self.assertEqual(self.decide(3, 31, 2), 'reroll')
        self.assertEqual(self.decide(3, 8, 2, 800), 'leave')
        self.assertEqual(self.decide(14, 80, 0), 'leave')

    def test_locked_slots_can_still_buy_lagers(self):
        self.st.update(slots=1,knowers=[dict(name='苦修',id='kuxiu',fated=True)])
        self.assertEqual(self.decide(13, 10, 3), 'reroll')

    def test_shop_third_refresh_then_leave(self):
        self.st.update(cur_round='13/14')
        lines=[dict(t=t,cx=x,cy=y) for t,x,y in [('知情者0/6',340,232),('桌边服务',320,100),
                                               ('更换',748,967),('下一回合',1203,967)]]
        with patch.object(es_shop.pilot,'check'), patch.object(es_shop.pilot,'save'), \
             patch.object(es_shop.pilot,'log'), patch.object(es_shop.pilot,'click') as click, \
             patch.object(es_shop.look,'look',return_value=(lines,)), \
             patch.object(es_shop,'stable_money',side_effect=[22,18,18,13,13,7,7]):
            self.assertTrue(es_shop.shop(self.st))
            self.assertEqual(click.call_count,3)
