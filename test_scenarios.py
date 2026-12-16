"""Offline checks for the paired trials and the target verification model."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
import evaluate_scenarios as ev
from target_guard import confirmed_target


class TargetTests(unittest.TestCase):
    def test_normal_target(self):
        read = Mock(return_value=1100)
        self.assertEqual(confirmed_target(1100,read,300,'1100'),1100)
        self.assertEqual(read.call_count,1)

    def test_low_and_high(self):
        for wrong in (110,71100,None):
            read = Mock(side_effect=[wrong,1100,wrong,1100])
            self.assertEqual(confirmed_target(wrong,read,300),1100)
            self.assertEqual(read.call_count,4)

    def test_persistent_spike(self):
        self.assertIsNone(confirmed_target(71100,lambda:71100,300,'1100'))

    def test_no_majority(self):
        read = Mock(side_effect=[1500,1500,1100,None])
        self.assertIsNone(confirmed_target(1100,read,300))

    def test_real_decline_is_allowed(self):
        read = Mock(return_value=900)
        self.assertEqual(confirmed_target(900,read,1100),900)
        self.assertEqual(read.call_count,4)


class ScenarioTests(unittest.TestCase):
    def test_separate_tracks_and_partial_runs(self):
        lines = []
        for targets in ([150,225,300],[150,250,400],[150,225],[150,300,200]):
            lines.append('开新局')
            for i,t in enumerate(targets,1):
                lines.append(f'10:00:00 {i}/3 0 / {t} 出弃 4 3 AF')
        with TemporaryDirectory() as d:
            log=Path(d)/'game.log'
            log.write_text('\n'.join(lines),encoding='utf8')
            self.assertEqual(ev.tracks(log),{(150,225,300):1,(150,250,400):1})

    def test_replay(self):
        cfg=ev.simulate.parser().parse_args(['--targets','150,225,300'])
        result=ev.pair((cfg,12))
        self.assertEqual(result,ev.pair((cfg,12)))
        for name in ('target_noise','verified_reads','correlated_reads'):
            self.assertEqual(result[1][name],result[1]['baseline'])

    def test_hand_bonus(self):
        cfg=ev.simulate.parser().parse_args(['--income','3','--money','5'])
        trial=ev.Trial(cfg,5,'baseline')
        trial.st['plays']=3
        trial.income()
        self.assertEqual(trial.money,12)

    def test_shared_deck(self):
        cfg=ev.simulate.parser().parse_args([])
        first=ev.Trial(cfg,12,'baseline')
        second=ev.Trial(cfg,12,'shop_outage')
        first.rnd=second.rnd=9
        self.assertEqual(first.stream('deck').random(),second.stream('deck').random())
        self.assertNotEqual(first.stream('deck').random(),second.stream('shop').random())

class AuditTests(unittest.TestCase):
    def test_same_round_score_delta(self):
        from audit_hands import audit
        rows=audit(['1/14 0 / 150 出弃 4 3 AF TM 9S 7M 7R 双发 116 play [4, 5]',
                    '1/14 124 / 150 出弃 3 3 AS TF 8S 6M 6R 成对 99 discard [1]',
                    '2/14 0 / 225 出弃 4 3 AF TM 9S 7M 7R 成对 80 play [4, 5]'])
        self.assertEqual(rows[0]['delta'],8)
        self.assertEqual(rows[0]['chosen'],'7M 7R')
        self.assertIsNone(rows[1]['predicted'])
        self.assertIsNone(rows[2]['observed'])

    def test_no_match_across_runs(self):
        from audit_hands import audit
        rows=audit(['1/14 0 / 150 出弃 4 3 AF TM 9S 7M 7R 双发 116 play [4, 5]',
                    '开新局','1/14 124 / 150 出弃 3 3 AS TF 8S 6M 6R 成对 99 play [1]'])
        self.assertIsNone(rows[0]['observed'])
