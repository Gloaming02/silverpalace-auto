import unittest
import strategy


class StrategyTests(unittest.TestCase):
    def setUp(self):
        self.state = dict(knowers=[dict(id='double', name='双射之冠', red=16)],
                          levels={}, plays=2, disc=0, seen=[])

    def test_take_guaranteed_win(self):
        cards = 'AS 9M 8M AM JM 7M 3R 9R'.split()
        action, _, choice = strategy.plan(cards, self.state, 2090)
        self.assertEqual(action, 'play')
        self.assertEqual(choice['分数'], 2090)

    def test_stage_four(self):
        import market
        self.state.update(cur_round="3/14", knowers=[], disc=2, plays=4)
        offers = [dict(t=name,cx=x,cy=y) for name,x,y in [
            ("二进之冠",1186,309), ("溢流",646,531), ("升格",1186,531)]]
        rows = market.offers(self.state, offers)
        self.assertEqual([r[1] for r in rows], ["二进之冠"])
        cards = "AR AF KM KR QM 6S 5R 5F".split()
        self.assertEqual(strategy.plan(cards,self.state,1100)[0], "discard")
        self.state["knowers"].append(rows[0][-1])
        self.assertEqual(strategy.plan(cards,self.state,1100)[2]["分数"], 884)

    def test_round_seven_modifier_order(self):
        import advise
        self.state['knowers']=[dict(id='named',name=n) for n in ('上流阶层','加冕','饱和集','首秀')]
        self.state['knowers'][2]['red']=4
        self.state['knowers'][3]['joy']=1.5
        self.assertEqual(advise.evaluate(['QS'],self.state)['分数'],900)

    def test_lager_at_full_capacity(self):
        import market
        self.state.update(cur_round='7/14', slots=1, played={'散证':10})
        rows=market.offers(self.state,[dict(t='孤独拉格',cx=646,cy=309),
                                      dict(t='提升散证等级',cx=646,cy=365)])
        self.assertEqual(rows[0][1],'孤独拉格')
        self.assertIsNone(rows[0][-1])

    def test_last_discard(self):
        self.state.update(plays=1, disc=1)
        cards = 'AS AM AR 9M 9R 7M 3R 2F'.split()
        action, drop, _ = strategy.plan(cards, self.state, 50000)
        self.assertEqual(action, 'discard')
        self.assertTrue(1 <= len(drop) <= 5)
        self.assertTrue(set(drop) <= set(range(1, 9)))


if __name__ == '__main__':
    unittest.main()
