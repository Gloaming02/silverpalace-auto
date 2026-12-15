"""Frames that are not 1920x1080 must never reach recognition: retry, then stop with the size seen."""
import os, tempfile, unittest
from unittest.mock import patch
import numpy as np
from PIL import Image
import capture, recog, campaign as c
from test_campaign import screen


def rect(w, h): return dict(left=0, top=0, width=w, height=h)


class GrabTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix='.png'); os.close(fd)

    def tearDown(self): os.remove(self.path)

    def grab(self, rects, frames):
        frames = iter(frames)
        def bg(path): Image.new('RGB', next(frames)).save(path); return True
        with patch.object(capture, 'find_window', return_value=1), \
             patch.object(capture.u, 'IsIconic', return_value=0), \
             patch.object(capture, 'client_rect', side_effect=rects), \
             patch.object(capture, 'bg_shot', side_effect=bg), \
             patch.object(capture.time, 'sleep') as sleep:
            return capture.grab(self.path), sleep.call_count

    def test_ok(self):
        (_, box), naps = self.grab([rect(1920, 1080)], [(1920, 1080)])
        self.assertEqual((box['width'], naps), (1920, 0))

    def test_retries_small_window_then_ok(self):
        (_, _), naps = self.grab([rect(1280, 720), rect(1920, 1080)], [(1920, 1080)])
        self.assertEqual(naps, 1)

    def test_retries_small_frame(self):  # window rect fine, but PrintWindow saw another size
        (_, _), naps = self.grab([rect(1920, 1080)] * 2, [(1280, 720), (1920, 1080)])
        self.assertEqual(naps, 1)

    def test_stops_with_size(self):
        with self.assertRaises(SystemExit) as e:
            self.grab([rect(1920, 1080)] * 4, [(1280, 720)] * 4)
        self.assertTrue(str(e.exception).startswith(capture.SIZE_ERR))
        self.assertIn('1280×720', str(e.exception))


class RecogTests(unittest.TestCase):
    def test_wrong_frame_size_reads_nothing(self):
        self.assertEqual(recog.read_hand(np.full((720, 1280, 3), 255, np.uint8)), [])

    def test_cut_glyph_drops_hand(self):
        a = np.zeros((1080, 1920, 3), np.uint8)
        with patch.object(recog, 'cards', return_value=[(500, 800), (610, 1060)]):  # 2nd card runs off the bottom
            self.assertEqual(recog.read_hand(a), [])

    def test_templates_skip_bad_and_stop_when_none(self):
        self.assertTrue(all(t.shape == recog.GLYPH for lst in recog.templates().values() for t in lst))
        with tempfile.TemporaryDirectory() as d, patch.object(recog, 'TPL', d):
            recog.imwrite(os.path.join(d, 'A_0.png'), np.zeros((20, 36), np.uint8))
            with self.assertRaises(SystemExit) as e: recog.templates()
            self.assertTrue(str(e.exception).startswith('模板缺失'))


class CampaignStopTests(unittest.TestCase):
    def test_size_error_stops_without_retry(self):
        with patch.object(c, 'f8', return_value=False), patch.object(c, 'watchdog'), \
             patch.object(c.sys, 'argv', ['test']), \
             patch.object(c.look, 'look', return_value=(screen('未知页面'),)), \
             patch.object(c, 'log') as log, patch.object(c, 'click'), patch.object(c, 'new_run'), \
             patch.object(c.pilot, 'run', side_effect=SystemExit(capture.SIZE_ERR + '：游戏画面是 1280×720')) as run, \
             patch.object(c.time, 'sleep'):
            c._main()
        self.assertEqual(run.call_count, 1)
        self.assertTrue(' '.join(map(str, log.call_args_list[-1].args)).startswith('STOP ' + capture.SIZE_ERR))


if __name__ == '__main__':
    unittest.main()
