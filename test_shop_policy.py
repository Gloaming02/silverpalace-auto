"""Checks for the offline budget policy."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from evaluate_extra import EXTRA
import shop_policy


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.st = dict(offline_eval=True, slots=6, max_plays=3, max_disc=3,
                       cur_round='3/14', levels={}, knowers=[])
        self.shop = [dict(name='同乐之冠', price=4, desc='宿命'), None, None, None]

    def pick(self, money=11, rnd=3):
        return shop_policy.choose(self.st, self.shop, money, rnd,
                                  [150,225,300,1500,2250],8,EXTRA)

    def test_same_scoring_samples_for_every_option(self):
        self.shop[1] = dict(name='镜中之冠', price=5, desc='')
        before = deepcopy((self.st,self.shop))
        with patch('shop_policy.coverage',side_effect=[.4,.52,.86]) as score:
            i,card = self.pick()
            self.assertEqual(i,1)
            self.assertFalse(card.get('temporary'))
            samples = [call.args[1] for call in score.call_args_list]
            self.assertEqual(len(samples),3)
            self.assertTrue(all(batch is samples[0] for batch in samples))
            self.assertEqual(score.call_args.args[2],1500)
        self.assertEqual(before,(self.st,self.shop))

    def test_reject_small_gain_or_sufficient_score(self):
        with patch('shop_policy.coverage',side_effect=[.62,.63]):
            self.assertIsNone(self.pick())
        with patch('shop_policy.coverage',return_value=.95):
            self.assertIsNone(self.pick())

    def test_protect_budget_and_slots(self):
        self.assertIsNone(self.pick(money=3))
        self.assertIsNone(self.pick(money=8,rnd=2))
        self.assertIsNone(self.pick(rnd=4))
        self.st['knowers']=[dict(name='镜中之冠',early_extra=True)]
        self.assertIsNone(self.pick())
        self.st['knowers']=[]
        self.st['slots']=3
        self.assertIsNone(self.pick())

    def test_no_future_information(self):
        import random
        state=random.getstate()
        shop_policy.probes.cache_clear()
        left=self.pick()
        shop_policy.probes.cache_clear()
        self.assertEqual(left,self.pick())
        self.assertEqual(state,random.getstate())

    def test_unknown_sale_is_priced_as_locked(self):
        # Four coins plus one interest step requires .024 improvement.
        # A locked or unverified slot costs another .01.
        for status, expected in [(None,False),(False,False),(True,True)]:
            self.shop[0].update(desc='',sellable=status)
            with patch('shop_policy.coverage',side_effect=[.60,.63]):
                self.assertEqual(self.pick() is not None,expected)
        self.shop[0].update(desc='宿命',sellable=True)
        with patch('shop_policy.coverage',side_effect=[.60,.63]):
            self.assertIsNone(self.pick())

    def test_keep_refresh_and_skip_income_only_offer(self):
        with patch('shop_policy.coverage',side_effect=AssertionError):
            self.assertIsNone(self.pick(money=23))
            self.assertIsNone(self.pick(money=15,rnd=1))
            self.shop[0].update(name='白银生长')
            self.assertIsNone(self.pick(money=11,rnd=2))

    def test_score_cap_and_last_play(self):
        self.st['knowers']=[dict(id='named',name='最后一战')]
        self.st['max_plays']=2
        hands=(('AM',),('AM',))
        self.assertEqual(shop_policy.coverage(self.st,hands,100),.84)
        self.assertEqual(shop_policy.coverage(self.st,hands,50),1)
