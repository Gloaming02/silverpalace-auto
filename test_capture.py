"""Normalize supported frames, reject mismatches and verify logical input coordinates."""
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

    def test_scaled_capture(self):
        for size in [(1280,720), (1366,768), (1600,900), (2560,1440), (3840,2160)]:
            with self.subTest(size=size):
                (_, box), naps = self.grab([rect(*size)], [size])
                self.assertEqual(box, rect(*size))
                self.assertEqual(naps, 0)
                with Image.open(self.path) as frame:
                    self.assertEqual(frame.size, capture.SIZE)
                w, h = size
                self.assertEqual(capture.native_point(960,540,w,h), (w//2,h//2))
                for x,y in [(0,0),(1919,1079),(1666,986),(699,969)]:
                    a,b = capture.native_point(x,y,w,h)
                    self.assertTrue(0 <= a < w and 0 <= b < h)
                    self.assertLessEqual(abs(a*1920/w - x), 1)
                    self.assertLessEqual(abs(b*1080/h - y), 1)

    def test_invalid_size_or_point(self):
        for size in [(0,0),(1024,576),(1280,800),(3440,1440)]:
            self.assertFalse(capture.supported(*size))
        for point in [(-1,0),(0,-1),(1920,0),(0,1080)]:
            with self.assertRaises(ValueError):
                capture.native_point(*point,1600,900)

    def test_mouse_mapping_and_resize_guard(self):
        import clicker
        from contextlib import ExitStack
        box = dict(left=30, top=80, width=1600, height=900)
        with ExitStack() as stack:
            def mock(name, **kw):
                return stack.enter_context(patch.object(clicker, name, **kw))
            game = mock("game", return_value=(1, box, True))
            move = mock("move_to", return_value=1)
            send = mock("send", return_value=1)
            mock("pos", return_value=(830, 530))
            mock("touch")
            stack.enter_context(patch.object(clicker.time, "sleep"))
            cmd = dict(op="drag", x=960, y=540, x2=1440, y2=810, size=[1600,900])
            self.assertTrue(clicker.handle(cmd.copy())["ok"])
            self.assertEqual(move.call_args_list[0].args, (830,530))
            self.assertEqual(move.call_args.args, (1230,755))
            send.reset_mock()
            self.assertFalse(clicker.handle(dict(cmd, size=[1280,720]))["ok"])
            game.side_effect = [(1,box,True),(1,dict(box,left=40),True)]
            self.assertFalse(clicker.handle(cmd.copy())["ok"])
            send.assert_not_called()

    def test_ok(self):
        (_, box), naps = self.grab([rect(1920, 1080)], [(1920, 1080)])
        self.assertEqual((box['width'], naps), (1920, 0))

    def test_retries_small_window_then_ok(self):
        (_, _), naps = self.grab([rect(1280, 800), rect(1920, 1080)], [(1920, 1080)])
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
    def test_720_glyph_is_scoped_to_720_capture(self):
        with patch.object(capture, 'last_size', (1920,1080)):
            native = recog.templates()
        with patch.object(capture, 'last_size', (1280,720)):
            scaled = recog.templates()
        self.assertGreater(len(scaled['4']), len(native['4']))
        for rank, templates in native.items():
            for glyph in templates:
                self.assertEqual(recog.rank(glyph, scaled)[0], rank)

    def test_uncertain_hand_reports_only_reliable_positions(self):
        import pilot
        hand = [dict(rank_conf=.8, suit_conf=.6) for _ in range(8)]
        hand[5]['rank_conf'] = .79
        self.assertFalse(pilot.confident(hand, 8))
        with patch.object(capture, 'last_size', (1280,720)):
            msg = pilot.hand_warning(hand, 8)
            self.assertIn('第6张', msg)
            self.assertIn('若游戏提供 1920×1080', msg)
            self.assertIn('无遮挡后重试', msg)
            self.assertIn('张数未确认', pilot.hand_warning(hand, 9))
        with patch.object(capture, 'last_size', capture.SIZE):
            self.assertNotIn('切换', pilot.hand_warning(hand, 8))

    def test_wrong_frame_size_reads_nothing(self):
        self.assertEqual(recog.read_hand(np.full((720, 1280, 3), 255, np.uint8)), [])

    def test_cut_glyph_drops_hand(self):
        a = np.zeros((1080, 1920, 3), np.uint8)
        with patch.object(recog, 'cards', return_value=[(500, 800), (610, 1060)]):  # 2nd card runs off the bottom
            self.assertEqual(recog.read_hand(a), [])

    def test_shipped_templates_cover_every_rank(self):
        t = recog.templates()
        self.assertEqual(set(t), set(recog.RANKS))
        self.assertTrue(all(x.shape == recog.GLYPH for lst in t.values() for x in lst))

    def test_glyph_fully_off_frame(self):  # empty crop: no cvtColor assertion, a shape callers reject
        self.assertNotEqual(recog.glyph(np.zeros((1080, 1920, 3), np.uint8), 500, 1075).shape, recog.GLYPH)

    def damaged(self, five):
        """Copy the shipped templates, replacing every 5 template by `five` (None = delete it)."""
        d = tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup)
        for f in os.listdir(recog.TPL):
            src = np.fromfile(os.path.join(recog.TPL, f), np.uint8)
            if f.startswith('5_'):
                if five is not None: recog.imwrite(os.path.join(d.name, f), five)
            else: src.tofile(os.path.join(d.name, f))
        return d.name

    def assert_stops_missing_5(self, five):
        with patch.object(recog, 'TPL', self.damaged(five)):
            with self.assertRaises(SystemExit) as e: recog.templates()
        self.assertTrue(str(e.exception).startswith('模板缺失'))
        self.assertIn('5', str(e.exception).split('（')[0])

    def test_missing_rank_stops(self): self.assert_stops_missing_5(None)
    def test_black_template_stops(self): self.assert_stops_missing_5(np.zeros(recog.GLYPH, np.uint8))
    def test_white_template_stops(self): self.assert_stops_missing_5(np.full(recog.GLYPH, 255, np.uint8))
    def test_wrong_size_template_stops(self): self.assert_stops_missing_5(np.zeros((20, 36), np.uint8))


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
