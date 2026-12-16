"""Offline Monte Carlo regression tests using observed draw batches."""
from collections import Counter
from copy import deepcopy
import unittest

import advise
import evaluate_mc as mc
import strategy


class RolloutTests(unittest.TestCase):
    def setUp(self):
        self.cards = 'AM KR KF TS 7R 6M 3R 3S'.split()
        self.st = dict(offline_eval=True,plays=3, disc=3, seen=[], last_play=False,
                       levels={'成对':[90,10], '散证':[20,3], '同族':[80,12]},
                       knowers=[dict(id='named', name='血蔷之冠', joy=1.5),
                                dict(id='named', name='孪生之冠'),
                                dict(id='named', name='饱和集', red=20)])

    def test_known_and_face_cards_excluded(self):
        pool = mc.unseen(self.cards,dict(self.st,seen=['AS','9S'],no_face=True))
        self.assertEqual(len(pool),len(set(pool)))
        self.assertFalse(set(pool).intersection(self.cards+['AS','9S']))
        self.assertFalse(any(c[0] in 'JQK' for c in pool))

    def test_keep_immediate_win_and_radiate(self):
        for need,extra in [(6000,[]),(20000,[dict(id='radiate',name='辐射')])]:
            st = dict(self.st,knowers=self.st['knowers']+extra)
            stats = Counter()
            self.assertEqual(mc.plan(self.cards,st,need,stats),strategy.plan(self.cards,st,need))
            self.assertEqual(stats['searches'],0)

    def test_last_discard_protects_four_to_flush(self):
        cards = 'AF AR KM QF JR 9R 5F 3F'.split()
        st = dict(self.st,plays=2,disc=1,knowers=[],levels={})
        base = strategy.plan(cards,st,954)
        self.assertTrue(mc.preserves_flush_draw(cards,st,base))
        self.assertFalse(mc.preserves_flush_draw(cards,dict(st,disc=2),base))
        self.assertEqual(mc.plan(cards,st,954,Counter()),base)

    def test_afu_round_twelve(self):
        # Starting hand and newly observed cards only. The policy sees each
        # batch after committing its action. The real last draw revealed 3/5.
        batches = ['QS TM TF 5S 2S','AS AF JM 8F 2F','JR 9F 8S 5R 4R',
                   'QM JS JF 6R 2R','KS 6F 5M']
        cards = self.cards
        st = self.st
        points = []
        for i, batch in enumerate(batches):
            st['last_play'] = st['plays']==1
            before = deepcopy((cards,st))
            stats = Counter()
            action, idx, _ = mc.plan(cards,st,20000-sum(points),stats)
            self.assertEqual(before,(cards,st))
            self.assertIn(stats['samples'],(0,64,128,256))
            self.assertEqual(len(set(idx)),5)
            chosen = [cards[j-1] for j in idx]
            if action=='play':
                result = advise.evaluate(chosen,st,discards=st['disc'])
                points.append(result['分数'])
                if len(result['计分牌'])==5:
                    st['knowers'][2]['red']+=4
                st['plays']-=1
            else:
                st['disc']-=1
            st['seen'].extend(chosen)
            self.assertEqual(len(batch.split()),len(chosen) if i<4 else 3)
            cards = sorted([c for c in cards if c not in chosen]+batch.split(),
                           key=lambda c:(-advise.RANKS.index(c[0]),'MRSF'.index(c[1])))
        self.assertEqual((st['plays'],st['disc']),(1,0))
        self.assertEqual(points,[7482,6240])
        self.assertTrue({'6R','6F'}.issubset(cards))
        # The two unknown cards are unnecessary for this lower bound.
        final = advise.evaluate(['6R','6F'],dict(st,last_play=True),discards=0)
        self.assertEqual(sum(points)+final['分数'],20334)
