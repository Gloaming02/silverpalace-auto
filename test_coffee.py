"""Exercise coffee loops with simulated screens and no game input."""
import os
import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np


@unittest.skipUnless(os.name == "nt", "Windows coffee client")
class CoffeeLoopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cwd = os.getcwd()
        try:
            cls.run_loop = staticmethod(runpy.run_path(str(Path(__file__).parent / "coffee/coffee.py"))["run"])
        finally:
            os.chdir(cwd)

    def simulate(self, mode, pages, reason, stop=False):
        user = Mock()
        user.FindWindowExW.return_value = 1
        user.GetForegroundWindow.return_value = 0 if stop else 1
        user.IsIconic.return_value = False
        user.GetAsyncKeyState.return_value = 0x8000 if stop else 0
        self.keys = user.keybd_event
        clicks = []
        pages = iter(pages)
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)

        def screen():
            nonlocal current
            current = next(pages)
            if "next" in current:
                frame[976:1000, 1650:1720, 1] = 255
            if "daily" in current:
                frame[:, 50:58, 1] = 255
            if "red" in current:
                frame[925:952, 1332:1362, 2] = 255
            return frame

        current = ()
        with patch.dict(self.run_loop.__globals__, u=user, STOP=Mock(exists=lambda: False),
                        sys=SimpleNamespace(argv=["coffee.py", mode]),
                        time=SimpleNamespace(sleep=lambda _: None, monotonic=lambda: 100),
                        screen=screen, match=lambda a, key: float(key in current),
                        order=lambda a, step: [0], selected=lambda a, step: [0],
                        levels=lambda a: [3] * 7, save=lambda *args: None,
                        log=lambda *args: None, click=lambda *xy: clicks.append(xy)):
            with self.assertRaisesRegex(SystemExit, reason):
                self.run_loop()
        return clicks

    def test_peak_many_replays_then_red_cost(self):
        reward = {"claim3"}
        received = {"exit", "again"}
        pages = [reward] + [reward, reward, received, received] * 1800
        pages += [{"claim3", "red"}] * 2
        self.assertEqual(self.simulate("peak", pages, "共领奖 1800 次"),
                         [(1298, 988), (1213, 988)] * 1800)

    def test_fast_three_cups_tap_once_and_replay(self):
        pages = [{"daily", "start"}] * 3
        cup = [{"beans", "next"}, {"mix", "next"}, {"heat"}, set(), {"heat"}]
        run = cup * 3 + [{"beans"}, set(), {"paused"}, {"endrun"}]
        pages += run + [{"claim3"}] * 2 + [{"exit", "again"}] * 2
        pages += run + [{"claim3", "red"}] * 2
        clicks = self.simulate("fast", pages, "共领奖 1 次")
        actions = [(1610, 988)] * 6 + [(191, 985), (1131, 640)]
        self.assertEqual(clicks, [(230, 248 + 4 * 106.67), (1666, 933)]
                         + actions + [(1298, 988), (1213, 988)] + actions)
        space = [(32, 57, 0, 0), (32, 57, 2, 0)]
        esc = [(27, 1, 0, 0), (27, 1, 2, 0)]
        self.assertEqual([c.args for c in self.keys.call_args_list], (space * 3 + esc) * 2)

    def test_fast_replay_then_red_cost(self):
        pages = [{"daily", "start"}] * 3 + [{"claim3"}] * 2
        pages += [{"exit", "again"}] * 2 + [{"claim3", "red"}] * 2
        clicks = self.simulate("fast", pages, "共领奖 1 次")
        self.assertEqual(clicks[2:], [(1298, 988), (1213, 988)])

    def test_fast_refill_does_not_count_as_reward(self):
        pages = [{"daily", "start"}] * 3 + [{"claim3"}] * 2 + [{"refill"}] * 2
        clicks = self.simulate("fast", pages, "共领奖 0 次")
        self.assertEqual(clicks[2:], [(1298, 988), (788, 763)])

    def test_peak_menu_mismatch_stops_before_start(self):
        pages = [{"peak", "peakstart"}] * 2
        self.assertEqual(self.simulate("peak", pages, "开局界面与模板不符"), [])

    def test_unverified_reward_layout(self):
        for mode, menu in [("fast", [{"daily", "start"}] * 3),
                           ("peak", [{"peak", "peakstart", "two"}] * 2)]:
            clicks = self.simulate(mode, menu + [{"claim", "cost"}], "无法核对")
            self.assertNotIn((1205, 990), clicks)

    def test_stop_while_waiting_for_focus(self):
        self.assertEqual(self.simulate("fast", [], "F8", stop=True), [])
