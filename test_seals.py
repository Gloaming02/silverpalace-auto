import unittest
from collections import Counter
from evaluate_wild import flush
from evaluate_rescue import Trial


class SealTests(unittest.TestCase):
    def setUp(self):
        self.st = dict(knowers=[],levels={},last_play=True,plays=1,disc=0,offline_eval=True)

    def test_wild_is_one_physical_card(self):
        hand = 'AM KM QM JM TS'.split()
        self.assertIsNone(flush(hand,self.st,None,False))
        score,idx,b,new = flush(hand,self.st,None,True)
        self.assertEqual((new,b['牌型']),('TS','族中秘闻'))
        self.assertEqual(idx,[1,2,3,4,5])
        self.assertEqual(hand[-1],'TS')
        reused = flush(hand,self.st,'TS',False)
        self.assertEqual(reused[0],score)
        self.assertIsNone(reused[3])
        self.assertIsNone(flush('AM KM QM JR TS'.split(),self.st,None,True))

    def test_last_hand(self):
        for name,total in [('升格',224),('赋权',520)]:
            t = Trial.__new__(Trial)
            t.stats,t.rnd,t.rescue = Counter(),4,0
            t.st = dict(self.st,seals=[name])
            hand = 'AS AM TS 7F 4M 2S'.split()
            kind,idx,_ = t.decide(hand,t.st,200)
            self.assertEqual(kind,'play')
            chosen = [hand[i-1] for i in idx]
            self.assertEqual(t.score_play(chosen)['分数'],total)
            self.assertEqual(t.score_play(chosen)['分数'],104)
            self.assertFalse(t.st['seals'])
