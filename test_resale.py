import unittest
from copy import deepcopy
import random

from evaluate_resale import Trial, refund


class ResaleTests(unittest.TestCase):
    def setUp(self):
        t = self.t = Trial.__new__(Trial)
        t.st = dict(slots=1, knowers=[], owned=[], cur_round='6/14')
        t.rnd, t.money, t.rate = 6, 6, 0
        t.sell, t.possible, t.trades = True, False, []
        t.policy = 'third'
        self.shop = [dict(name='双射之冠',price=8,desc=''),None,None,None]

    def test_logged_prices_and_missing_evidence(self):
        for name,paid in [('承继之冠',4),('镜中之冠',5)]:
            card = dict(name=name,paid=paid)
            self.assertIsNone(refund(card))
            self.assertEqual(refund(dict(card,sellable=True)),2)
            self.assertIsNone(refund(dict(card,sellable=True,desc='宿命')))
        for paid in (None, True, -1, 99):
            self.assertIsNone(refund(dict(paid=paid,sellable=True)))

    def test_same_name_different_instances(self):
        t = self.t
        t.rate, t.eligibility = 1, random.Random(0)
        t.st['slots'] = 6
        offer = dict(name='同谋',price=4,desc='')
        for attrs,expected in [({},2),({'desc':'宿命'},None),({'sellable':False},None)]:
            shop = [dict(offer,**attrs),None,None,None]
            rec = t.shop_rows(shop)[0][-1]
            self.assertEqual(refund(rec),expected)
            self.assertEqual(rec,t.shop_rows(shop)[0][-1])

    def test_trade_accounting(self):
        t = self.t
        card = dict(name='特权',sellable=True,priority=9,paid=5)
        t.st.update(knowers=[card],owned=['特权'])
        before = deepcopy(t.st)
        t.sell = False
        self.assertFalse(t.extra_purchase(self.shop))
        self.assertTrue(t.possible)
        self.assertEqual(t.st,before)
        t.sell = True
        t.money = 5
        self.assertFalse(t.extra_purchase(self.shop))
        self.assertEqual(t.st,before)
        t.money = 6
        self.assertTrue(t.extra_purchase(self.shop))
        self.assertEqual(t.money,0)
        self.assertEqual(t.st['owned'],['双射之冠'])
        self.assertEqual(t.trades,[(6,'特权',5,2,'双射之冠',8)])
        self.assertIsNone(self.shop[0])
