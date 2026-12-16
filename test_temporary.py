import unittest
import market
from evaluate_temporary import temporary, replacement, Trial


def item(name, price=4, desc=''):
    return dict(name=name, price=price, desc=desc, sellable=True)


class TemporaryTests(unittest.TestCase):
    def setUp(self):
        self.st = dict(slots=2,knowers=[],cur_round='6/14')
        self.shop = [item('血亲之冠'),None,None,None]

    def test_unknown_and_bound(self):
        card = self.shop[0]
        del card['sellable']
        self.assertIsNone(market.sale_status(card))
        self.assertIsNone(temporary(self.st,self.shop,8,3))
        for text in ('宿 命','无 氵 去卖出或縫毁','无法出售','不可卖出','禁止出售'):
            self.assertIs(market.sale_status(dict(card,desc=text,sellable=True)),False)
        self.assertIs(market.sale_status(dict(card,sellable=False)),False)
        self.assertIsNone(market.sale_status(dict(card,sellable='true')))
        self.assertIs(market.sale_status(dict(card,sellable=True)),True)
        self.assertIsNone(market.sale_status(card))
        self.st['knowers']=[dict(name='节俭'),dict(name='血亲之冠',temporary=True,weight=7)]
        self.assertIsNone(replacement(self.st,[item('双射之冠',8)],8,6))

    def test_buy(self):
        i,k = temporary(self.st,self.shop,4,3)
        self.assertTrue(k['temporary'])
        self.assertEqual(i,0)
        self.assertIsNone(temporary(self.st,self.shop,3,3))
        self.assertIsNone(temporary(self.st,self.shop,4,4))
        self.shop[0]['desc'] = '宿命：无法卖出或摧毁'
        self.assertIsNone(temporary(self.st,self.shop,10,1))

    def test_shop_timing_and_sale(self):
        t = Trial.__new__(Trial)
        t.mode = 'emergency'
        t.buys, t.trades, t.sell = [], [], True
        t.st = dict(self.st, owned=[])
        t.money, t.rnd = 12, 2
        self.assertFalse(t.extra_purchase(self.shop))
        t.rnd = 3
        self.assertTrue(t.extra_purchase(self.shop))
        self.assertEqual(t.money,8)
        second = [item('首秀'),None,None,None]
        self.assertFalse(t.extra_purchase(second))
        t.mode = 'third'
        self.assertTrue(t.extra_purchase(second))
        t.rnd = 6
        upgrade = [item('双射之冠',8),None,None,None]
        self.assertFalse(t.extra_purchase(upgrade))
        t.money = 8
        self.assertTrue(t.extra_purchase(upgrade))
        self.assertEqual(t.money,0)
        self.assertEqual(t.st['owned'],['首秀','双射之冠'])
        self.assertEqual(len(t.st['knowers']),2)
        self.assertEqual(len(t.trades),1)

    def test_upgrade(self):
        _,k = temporary(self.st,self.shop,4,3)
        self.st['knowers'] = [dict(name='节俭'),k]
        offer = [item('双射之冠',8),None,None,None]
        self.assertIsNone(replacement(self.st,offer,7,6))
        self.assertIsNone(replacement(self.st,offer,8,4))
        self.assertEqual(replacement(self.st,offer,8,6)[:2],(1,0))
        self.assertIsNone(replacement(self.st,[item('节俭')],8,6))
        k['fated']=True
        self.assertIsNone(replacement(self.st,offer,8,6))
        self.assertEqual(len(self.st['knowers']),2)
