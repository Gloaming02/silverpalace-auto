from copy import deepcopy
import unittest
from unittest.mock import patch

from evaluate_bridge import choose


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.st = dict(knowers=[],slots=2,max_plays=3,max_disc=3,cur_round='6/14')
        self.shop = [dict(name='血亲之冠',price=4,desc=''),None,None,None]

    def pick(self, money=5, sell=True):
        return choose(self.st,self.shop,money,6,[3000]*14,8,sell)

    def test_emergency_only(self):
        with patch('shop_policy.coverage',return_value=.8):
            self.assertIsNone(self.pick())
        before = deepcopy((self.st,self.shop))
        with patch('shop_policy.coverage',side_effect=[.4,.8]):
            self.assertEqual(self.pick()[:3],(0,None,0))
        self.assertEqual(before,(self.st,self.shop))

    def test_compare_all_eligible_substitutions(self):
        a = dict(name='跳跃',sellable=True,paid=4)
        b = dict(name='首秀',sellable=True,paid=5)
        self.st['knowers'] = [a,b]
        with patch('shop_policy.coverage',side_effect=[.5,.61,.83]):
            self.assertEqual(self.pick(2)[:3],(0,1,2))
        self.assertIsNone(self.pick(2,False))
        b['fated'] = True
        a.pop('sellable')
        self.assertIsNone(self.pick(5))

class ShopScreenTests(unittest.TestCase):
    def test_observed_screen(self):
        import simulate
        cfg = simulate.parser().parse_args([])
        cfg.shop_screens = [['同乐之冠','特权','烟熏拉格','献礼']]
        run = simulate.Run(cfg,1)
        a = run.draw_shop()
        self.assertEqual([item['name'] for item in a],cfg.shop_screens[0])
        a[0] = None
        self.assertEqual(run.draw_shop()[0]['name'],'同乐之冠')

    def test_unknown_offer_stays_in_slot(self):
        import simulate
        cfg = simulate.parser().parse_args([])
        cfg.shop_screens = [['威慑','趋光','完美拉格','衰变']]
        run = simulate.Run(cfg,2)
        self.assertEqual(run.draw_shop()[0]['price'],99)
