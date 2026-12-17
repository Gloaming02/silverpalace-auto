import unittest

import advise
from evaluate_lineup import Trial, priority


class LineupTests(unittest.TestCase):
    def test_final_shop(self):
        t = Trial.__new__(Trial)
        t.policy_mode,t.policy,t.rnd,t.money = 'late','budget',13,16
        t.cfg = type('Config',(),{'targets':range(14),'hand':8})()
        t.st = dict(slots=6,knowers=[dict(name='同谋')],owned=['同谋'],cur_round='13/14')
        t.topups = []
        shop = [dict(name='弃子之冠',price=6,desc=''),None,None,None]
        t.rnd = 12
        self.assertFalse(t.extra_purchase(shop))
        t.rnd = 13
        self.assertTrue(t.extra_purchase(shop))
        self.assertEqual(t.money,10)
        self.assertEqual(t.topups,['弃子之冠'])
        self.assertFalse(t.extra_purchase(shop))

    def test_late_growth(self):
        for name in ('苦修','双射之冠','饱和集'):
            self.assertLess(priority(name,{},set(),1),priority(name,{},set(),6))
        self.assertGreater(priority('亲与爱',{}, {'同盟'},1),priority('亲与爱',{},set(),1))

    def test_actual_last_hands(self):
        held = [dict(id='named',name='同乐之冠',red=10),dict(id='named',name='饱和集',red=34),
                dict(id='kuxiu',name='苦修',mult=1.9,joy=1.5),dict(id='named',name='同谋')]
        st = dict(knowers=held,levels={'双发':[80,6]},last_play=False,offline_eval=True)
        def score():
            return [advise.evaluate(c.split(),st,discards=2)['分数']
                    for c in ('QF JM JS 9R 9F','AS KR KF 6R 6F')]
        self.assertEqual(score(),[18231,17304])
        held.append(dict(id='named',name='弃子之冠'))
        self.assertEqual(score(),[21735,20790])
