"""Background clicks (--input=background) must never bring the game forward, must leave the cursor where
the user had it, and must wrap the click in activate / deactivate messages."""
import json, unittest
from unittest.mock import MagicMock, patch
import act, clicker

BOX = dict(left=320, top=156, width=1920, height=1080)


class WaitIdleTests(unittest.TestCase):
    def idle(self, points, buttons=0):
        clock = iter(i * 0.03 for i in range(1000))
        with patch.object(clicker, 'pos', side_effect=points), \
             patch.object(clicker, 'u') as u, \
             patch.object(clicker.time, 'monotonic', side_effect=lambda: next(clock)), \
             patch.object(clicker.time, 'sleep'):
            u.GetAsyncKeyState.return_value = buttons
            return clicker.wait_idle(0.25, 1.0)

    def test_still_cursor(self):
        self.assertTrue(self.idle([(5, 5)] * 100))

    def test_moving_cursor_times_out(self):
        self.assertFalse(self.idle([(i, 5) for i in range(100)]))

    def test_held_button_times_out(self):  # the user is dragging something
        self.assertFalse(self.idle([(5, 5)] * 100, 0x8000))


class ModeArgTests(unittest.TestCase):
    def test_values(self):
        self.assertEqual(act.mode_arg(['campaign.py', '--one']), 'front')
        self.assertEqual(act.mode_arg(['campaign.py', '--input=background']), 'background')
        self.assertEqual(act.mode_arg(['campaign.py', '--input=post']), 'front')  # bare PostMessage misses most buttons
        self.assertEqual(act.mode_arg(['campaign.py', '--input=nope']), 'front')


class ActTests(unittest.TestCase):
    def send(self, mode, op='click'):
        sock = MagicMock(); sock.recv.return_value = b'{"ok": true}'
        with patch.object(act, 'MODE', mode), \
             patch.object(act.socket, 'create_connection', return_value=sock), \
             patch('capture.find_window', return_value=1), \
             patch('capture.u') as u, \
             patch('capture.client_rect', return_value=BOX):
            u.IsIconic.return_value = 0
            act.act(op, 10, 20)
        return json.loads(sock.sendall.call_args[0][0])

    def test_front_sends_no_mode(self):  # old clickers keep working unchanged
        self.assertNotIn('mode', self.send('front'))

    def test_background_mode_travels_with_click(self):
        self.assertEqual(self.send('background')['mode'], 'background')

    def test_ping_has_no_mode(self):
        self.assertNotIn('mode', self.send('background', 'ping'))


class BgInputTests(unittest.TestCase):
    def run_op(self, cmd, box=BOX, idle=True):
        u = MagicMock(); u.PostMessageW.return_value = 1
        with patch.object(clicker, 'u', u), \
             patch.object(clicker, 'game', return_value=(7, box, False)), \
             patch.object(clicker, 'pos', return_value=(-900, 500)), \
             patch.object(clicker, 'wait_idle', return_value=idle), \
             patch.object(clicker.time, 'sleep'):
            r = clicker.handle(cmd)
        msgs = [(c.args[1], c.args[2]) for c in u.PostMessageW.call_args_list]
        return r, msgs, [c.args for c in u.SetCursorPos.call_args_list], u

    def test_click_message_order(self):
        _, msgs, _, _ = self.run_op(dict(op='click', x=100, y=200, mode='background'))
        self.assertEqual([m for m, _ in msgs if m in (0x200, 0x201, 0x202)], [0x200, 0x201, 0x202])

    def test_hover_parks_cursor_then_gives_it_back(self):
        r, msgs, cur, u = self.run_op(dict(op='click', x=100, y=200, mode='background'))
        self.assertTrue(r['ok'])
        self.assertEqual(cur[0], (420, 356))  # client (100,200) on a window whose client starts at (320,156)
        self.assertEqual(cur[-1], (-900, 500))
        u.SetForegroundWindow.assert_not_called()

    def test_click_wrapped_in_activate_and_deactivate(self):
        _, msgs, _, _ = self.run_op(dict(op='click', x=100, y=200, mode='background'))
        self.assertEqual(msgs[0], (0x1C, 1))  # WM_ACTIVATEAPP TRUE first
        self.assertEqual(msgs[-2:], [(0x6, 0), (0x1C, 0)])  # WA_INACTIVE, ACTIVATEAPP FALSE last

    def test_drag_holds_button_while_moving(self):
        r, msgs, _, _ = self.run_op(dict(op='drag', x=340, y=500, x2=340, y2=300, mode='background'))
        self.assertTrue(r['ok'])
        moves = [w for m, w in msgs if m == 0x200]
        self.assertEqual(moves[0], 0)
        self.assertTrue(all(w == 1 for w in moves[1:]))  # MK_LBUTTON while dragging

    def test_hover_waits_while_user_moves_mouse(self):  # nothing is sent, so a retry cannot double-click
        r, msgs, cur, _ = self.run_op(dict(op='click', x=100, y=200, mode='background'), idle=False)
        self.assertFalse(r['ok']); self.assertIn('鼠标', r['err']); self.assertEqual((msgs, cur), ([], []))

    def test_hover_reports_cursor_moved_during_click(self):  # pos() never matches the parked target here
        r, _, _, _ = self.run_op(dict(op='click', x=100, y=200, mode='background'))
        self.assertTrue(r['ok']); self.assertTrue(r['moved'])

    def test_outside_game_refused(self):
        r, msgs, _, _ = self.run_op(dict(op='click', x=1920, y=10, mode='background'))
        self.assertFalse(r['ok']); self.assertEqual(msgs, [])

    def test_wrong_size_refused(self):
        r, msgs, _, _ = self.run_op(dict(op='click', x=10, y=10, mode='background'), dict(BOX, width=1280, height=720))
        self.assertFalse(r['ok']); self.assertEqual(msgs, [])


if __name__ == '__main__':
    unittest.main()
