import os, unittest
import simulate

HERE = os.path.dirname(os.path.abspath(__file__))


class SimulateTests(unittest.TestCase):
    def test_parse_log(self):
        real = simulate.parse_log(os.path.join(HERE, 'tests_data', 'sample_log.txt'))
        self.assertEqual(real['targets'], [150, 300, 2000])
        self.assertEqual((real['plays'], real['disc']), (4, 3))
        self.assertEqual((real['income'], real['reroll'], real['money']), (6, 5, 3))
        self.assertEqual(sum(real['offers'].values()), 6)
        self.assertEqual(real['disagree'], {2: {300: 2, 30: 1}})  # an OCR misread is outvoted
        self.assertEqual([(r['reached'], r['won']) for r in real['runs']], [(3, False)])

    def test_parse_old_log_without_verified_targets(self):
        import tempfile
        with open(os.path.join(HERE, 'tests_data', 'sample_log.txt'), encoding='utf-8') as f:
            lines = [l for l in f if '目标已核对' not in l]
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'old.log')
            with open(path, 'w', encoding='utf-8') as f: f.writelines(lines)
            real = simulate.parse_log(path)
        self.assertEqual(real['targets_from'], '出弃')  # falls back to the first hand's 出弃 line
        self.assertEqual(len(real['targets']), 3)

    def test_run_is_reproducible(self):
        cfg = simulate.parser().parse_args(['--targets', '150,225,300'])
        a = simulate.Run(cfg, 7).play(); b = simulate.Run(cfg, 7).play()
        self.assertEqual(a, b)
        self.assertIn(a['won'], (True, False))

    def test_misread_target(self):
        cfg = simulate.parser().parse_args(['--targets', '150,225,300', '--misread', '1'])
        run = simulate.Run(cfg, 3)
        self.assertNotEqual(run.misread(3150), 3150)
        run.play()


if __name__ == '__main__':
    unittest.main()
