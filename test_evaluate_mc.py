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


class KickerTests(unittest.TestCase):
    def setUp(self):
        self.st = dict(offline_eval=True, plays=3, disc=1, last_play=False,
                       seen='2S 5S 9S TR 6S QR AM AF'.split(),
                       levels={'成对':[75,8], '散证':[30,5], '四家族':[120,12], '连环':[160,16]},
                       knowers=[dict(id='named', name='顺与从', red=10),
                                dict(id='named', name='节俭')])
        self.cards = 'KM 6M 6R 6F 5M 4S 4F 2R'.split()

    def test_same_drop_and_distinct_draw_counts(self):
        choices = advise.solve(self.cards,self.st,discards=1)
        base = ('discard', [7,3,4,1], choices[0])
        moves = mc.kicker_moves(self.cards,self.st,choices,base)
        self.assertIn([1,3,4,7],[m['位置'] for m in moves])
        self.assertEqual({len(m['位置']) for m in moves},{3,4,5})
        for m in moves:
            self.assertEqual(m['分数'],2016)
            self.assertEqual(m['牌型'],'成对')
            self.assertEqual(len(m['计分牌']),2)
            self.assertEqual(len(m['位置']),len(set(m['位置'])))

    def test_guards(self):
        for change in [dict(plays=1),dict(disc=2),dict(knowers=[dict(id='radiate',name='辐射')])]:
            st = dict(self.st,**change)
            choices = advise.solve(self.cards,st,discards=st['disc'])
            base = ('play',choices[0]['位置'],choices[0])
            self.assertFalse(mc.kicker_moves(self.cards,st,choices,base))
        for enabled in (False,True):
            a,idx,b = mc.plan(self.cards,self.st,2000,Counter(),kickers=enabled)
            self.assertEqual(a,'play')
            self.assertGreaterEqual(b['分数'],2000)

    def test_afu_11_logged_batches(self):
        # The agent cannot see the next batch until its action is fixed.
        cards = 'TR 9S 6S 5M 5S 4S 2R 2S'.split()
        st = dict(self.st,disc=3,seen=[])
        batches = ['6M AF AM QR','4F 6F 6R KM','3R 7R 8S AR','2F 7M AS JF KS']
        scores = []
        for i in range(5):
            st['last_play'] = st['plays']==1
            before = deepcopy((cards,st))
            action,idx,move = mc.plan(cards,st,15000-sum(scores),Counter(),kickers=True)
            self.assertEqual(before,(cards,st))
            chosen = [cards[j-1] for j in idx]
            if action == 'play':
                hand = advise.evaluate(chosen,st,discards=st['disc'])
                scores.append(hand['分数'])
                st['plays'] -= 1
            else:
                st['disc'] -= 1
            st['seen'].extend(chosen)
            if i < len(batches):
                batch = batches[i].split()
                self.assertEqual(len(chosen),len(batch))
                cards = sorted([c for c in cards if c not in chosen]+batch,
                               key=lambda c:(-advise.RANKS.index(c[0]),'MRSF'.index(c[1])))
        self.assertEqual(scores,[2016,12470,2196])
        self.assertEqual((sum(scores),st['disc']),(16682,1))
