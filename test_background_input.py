"""No live game or desktop input. The fake cursor follows successful moves."""
import ctypes
import json
import socket
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

import act
import campaign
import capture
import clicker

BOX = dict(left=320, top=156, width=1920, height=1080)
MOVE, DOWN, UP = 0x200, 0x201, 0x202
OLD = (-900, 500)


class InputTests(unittest.TestCase):
    def replace(self, obj, name, value):
        p = patch.object(obj, name, value)
        self.addCleanup(p.stop)
        return p.start()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.stop = Path(tmp.name) / 'card.stop'
        self.replace(act, 'STOP_FILE', self.stop)
        self.keys = {}
        self.u = Mock()
        self.u.GetAsyncKeyState.side_effect = lambda k: self.keys.get(k, 0)
        self.u.IsIconic.return_value = 0
        self.u.PostMessageW.return_value = 1
        self.replace(ctypes.windll, 'user32', self.u)
        self.replace(clicker, 'u', self.u)
        self.replace(capture, 'u', self.u)


class GestureTests(InputTests):
    def setUp(self):
        super().setUp()
        self.now, self.tick = 0, None
        self.cursor = OLD
        self.h, self.box, self.fg = 7, BOX, False
        self.u.SetCursorPos.side_effect = self.place
        self.replace(clicker, 'time', SimpleNamespace(monotonic=lambda: self.now, sleep=self.sleep))
        self.replace(clicker, 'game', lambda: (self.h, self.box, self.fg))
        def read_cursor(ptr):
            ptr._obj.x, ptr._obj.y = self.cursor
            return 1
        self.u.GetCursorPos.side_effect = read_cursor

    def place(self, x, y):
        self.cursor = (x, y)
        return 1

    def sleep(self, duration):
        self.now += duration
        if self.tick:
            self.tick()

    def after(self, msg, action):
        def tick():
            if self.messages and self.messages[-1][0] == msg:
                self.tick = None
                action()
        self.tick = tick

    @property
    def messages(self):
        return [c.args[1:] for c in self.u.PostMessageW.call_args_list]

    @property
    def mouse(self):
        return [(m, w, (lp & 65535, lp >> 16)) for m, w, lp in self.messages if m in (MOVE, DOWN, UP)]

    @property
    def positions(self):
        return [c.args for c in self.u.SetCursorPos.call_args_list]

    def send(self, op='click', **kwargs):
        cmd = dict(op=op, mode='background', hwnd=7, size=[1920, 1080], x=100, y=200, x2=220, y2=80)
        result = clicker.handle({**cmd, **kwargs})
        for method in ('SetForegroundWindow', 'BringWindowToTop', 'mouse_event', 'keybd_event'):
            getattr(self.u, method).assert_not_called()
        return result

    def test_click_parks_once_and_restores_only_its_own_cursor(self):
        r = self.send()
        self.assertTrue(r['ok'])
        self.assertFalse(r['moved'])
        self.assertEqual(r['sent'], 3)
        self.assertEqual(self.mouse, [(MOVE, 0, (100, 200)), (DOWN, 1, (100, 200)), (UP, 0, (100, 200))])
        self.assertEqual(self.positions, [(420, 356), OLD])
        self.assertEqual(self.messages[:3], [(0x1C, 1, 0), (6, 1, 0), (7, 0, 0)])
        self.assertEqual(self.messages[-3:], [(8, 0, 0), (6, 0, 0), (0x1C, 0, 0)])

    def test_switch_from_front_cancels_pending_delayed_restore(self):
        pending = dict(hwnd=123, pos=(4, 7), t=0)
        self.replace(clicker, '_saved', pending)
        self.assertTrue(self.send()['ok'])
        self.assertIsNone(pending['hwnd'])

    def test_foreground_game_gets_no_synthetic_focus_messages(self):
        self.fg = True
        self.assertTrue(self.send()['ok'])
        self.assertEqual([m for m, _, _ in self.messages], [MOVE, DOWN, UP])

    def test_user_switched_to_game_after_up(self):
        self.after(UP, lambda: setattr(self, 'fg', True))
        self.assertTrue(self.send()['ok'])
        self.assertEqual(self.messages[-1][0], UP)

    def test_switch_to_game_during_cleanup_stops_deactivation(self):
        def switch(h, msg, wp, lp):
            if msg == clicker.WM_KILLFOCUS:
                self.fg = True
            return 1
        self.u.PostMessageW.side_effect = switch
        self.assertTrue(self.send()['ok'])
        self.assertEqual(self.messages[-1], (clicker.WM_KILLFOCUS, 0, 0))

    def test_activation_failure_only_undoes_successful_messages(self):
        self.u.PostMessageW.side_effect = lambda h, m, w, lp: m != 6
        self.assertFalse(self.send()['ok'])
        self.assertEqual(self.messages, [(0x1C, 1, 0), (6, 1, 0), (0x1C, 0, 0)])
        self.assertEqual(self.positions, [])

    def test_scaled_move_and_negative_monitor_coordinates(self):
        self.box = dict(BOX, width=1280, height=720, left=-1280)
        r = self.send('move', x=960, y=540, size=[1280, 720])
        self.assertTrue(r['ok'])
        self.assertEqual(self.mouse, [(MOVE, 0, (640, 360))])
        self.assertEqual(self.positions, [(-640, 516), OLD])

    def test_drag_includes_every_held_step_and_scaled_endpoints(self):
        self.box = dict(BOX, width=1280, height=720)
        r = self.send('drag', x=360, y=720, x2=720, y2=360, size=[1280, 720])
        self.assertTrue(r['ok'])
        self.assertFalse(r['moved'])
        self.assertEqual(r['sent'], 15)
        steps = [(MOVE, 1, (240 + 20*k, 480 - 20*k)) for k in range(1, 13)]
        self.assertEqual(self.mouse, [(MOVE, 0, (240, 480)), (DOWN, 1, (240, 480)), *steps, (UP, 0, (480, 240))])
        self.assertEqual(self.positions, [(560, 636)] + [(320+x, 156+y) for _, _, (x, y) in steps] + [OLD])

    def test_initial_move_failure_never_presses(self):
        self.u.PostMessageW.side_effect = lambda h, m, w, lp: m != MOVE
        r = self.send()
        self.assertFalse(r['ok'])
        self.assertEqual(r['sent'], 0)
        self.assertEqual(self.mouse, [(MOVE, 0, (100, 200))])

    def test_failed_down_does_not_send_an_orphan_up(self):
        self.u.PostMessageW.side_effect = lambda h, m, w, lp: m != DOWN
        self.assertFalse(self.send()['ok'])
        self.assertEqual([m for m, _, _ in self.mouse], [MOVE, DOWN])

    def test_failed_up_is_uncertain(self):
        self.u.PostMessageW.side_effect = lambda h, m, w, lp: m != UP
        r = self.send()
        self.assertFalse(r['ok'])
        self.assertTrue(r['uncertain'])
        self.assertNotIn('未操作', r['err'])
        self.assertEqual(r['sent'], 2)

    def test_failed_seventh_drag_step_releases_at_last_confirmed_position(self):
        self.u.PostMessageW.side_effect = lambda h, m, w, lp: not (m == MOVE and w and lp & 65535 == 170)
        r = self.send('drag')
        self.assertFalse(r['ok'])
        self.assertTrue(r['uncertain'])
        self.assertEqual(r['sent'], 9)
        self.assertEqual(self.mouse[-2:], [(MOVE, 1, (170, 130)), (UP, 0, (160, 140))])

    def test_takeover_before_down_does_not_pull_back_even_one_pixel(self):
        self.after(MOVE, lambda: self.place(421, 356))
        r = self.send()
        self.assertTrue(r['moved'])
        self.assertFalse(r.get('retryable'))
        self.assertEqual(self.positions, [(420, 356)])
        self.assertEqual(self.cursor, (421, 356))
        self.assertEqual([m for m, _, _ in self.mouse], [MOVE])

    def test_reported_tap_between_polls_does_not_reclaim_the_cursor(self):
        self.after(MOVE, lambda: self.keys.update({1: 1}))
        r = self.send()
        self.assertTrue(r['moved'])
        self.assertEqual(self.positions, [(420, 356)])
        self.assertEqual([m for m, _, _ in self.mouse], [MOVE])

    def test_takeover_during_drag_stops_all_motion_and_pairs_up(self):
        self.after(DOWN, lambda: self.place(33, 44))
        r = self.send('drag')
        self.assertTrue(r['uncertain'])
        self.assertTrue(r['moved'])
        self.assertEqual(self.positions, [(420, 356)])
        self.assertEqual(self.cursor, (33, 44))
        self.assertEqual([m for m, _, _ in self.mouse], [MOVE, DOWN, UP])

    def test_no_parking_needed_still_reports_late_takeover(self):
        self.cursor = (420, 356)
        self.after(UP, lambda: self.place(51, 82))
        self.assertTrue(self.send()['moved'])
        self.assertEqual(self.positions, [])

    def test_takeover_after_up_is_reported_without_repositioning(self):
        self.after(UP, lambda: self.place(11, 12))
        r = self.send()
        self.assertTrue(r['ok'])
        self.assertTrue(r['moved'])
        self.assertEqual(self.positions, [(420, 356)])

    def test_clipped_cursor_is_not_forced_back_to_target(self):
        self.u.SetCursorPos.side_effect = lambda x, y: self.place(20, 20)
        r = self.send()
        self.assertFalse(r['ok'])
        self.assertTrue(r['moved'])
        self.assertEqual((self.positions, self.mouse), ([(420, 356)], []))

    def test_button_pressed_during_activation_prevents_parking(self):
        self.after(7, lambda: self.keys.update({1: 0x8000}))
        self.assertFalse(self.send()['ok'])
        self.assertEqual((self.positions, self.mouse), ([], []))

    def test_moving_cursor_and_held_buttons_time_out(self):
        self.tick = lambda: self.place(round(self.now * 1000), 1)
        self.assertIsNone(clicker.wait_idle(limit=0.5))
        self.tick = None
        self.keys[2] = 0x8000
        r = self.send()
        self.assertFalse(r['ok'])
        self.assertFalse(r.get('retryable'))
        self.assertEqual((self.messages, self.positions), ([], []))

    def test_invalid_coordinates_window_and_size(self):
        for bad in [dict(x=-1), dict(y=1080), dict(x2=1920), dict(y2=-1), dict(hwnd=8), dict(size=[1280, 720])]:
            with self.subTest(bad=bad):
                self.assertFalse(self.send('drag', **bad)['ok'])
        self.box = dict(BOX, width=1280, height=800)
        self.assertFalse(self.send(size=[1280, 800])['ok'])
        self.assertEqual((self.messages, self.positions), ([], []))

    def test_window_change_during_idle_cancels_before_activation(self):
        for attr, new in [('box', dict(BOX, left=321)), ('box', dict(BOX, height=720)), ('h', 8), ('fg', True)]:
            with self.subTest(attr=attr):
                self.h, self.box, self.fg = 7, BOX, False
                self.tick = lambda: setattr(self, attr, new)
                self.assertFalse(self.send()['ok'])
        self.h, self.box, self.fg = 7, BOX, False
        self.tick = lambda: setattr(self.u.IsIconic, 'return_value', 1)
        self.assertFalse(self.send()['ok'])
        self.assertEqual((self.messages, self.positions), ([], []))

    def test_temporary_game_focus_during_idle_invalidates_the_target(self):
        self.tick = lambda: setattr(self, 'fg', self.now < .15)
        self.assertFalse(self.send()['ok'])
        self.assertEqual((self.messages, self.positions), ([], []))

    def test_press_in_game_during_idle_invalidates_the_target(self):
        self.fg = True
        self.tick = lambda: self.keys.update({1: 0x8000 if self.now < .15 else 0})
        self.assertFalse(self.send()['ok'])
        self.assertEqual((self.messages, self.positions), ([], []))

    def test_movement_in_another_application_can_settle(self):
        self.tick = lambda: self.place(400, 300) if self.now < .15 else None
        self.assertTrue(self.send()['ok'])
        self.assertEqual(self.cursor, (400, 300))
        self.assertEqual([m for m, _, _ in self.mouse], [MOVE, DOWN, UP])

    def test_minimized_during_hover_never_presses(self):
        self.after(MOVE, lambda: setattr(self.u.IsIconic, 'return_value', 1))
        self.assertFalse(self.send()['ok'])
        self.assertEqual([m for m, _, _ in self.mouse], [MOVE])

    def test_client_disconnect_during_idle_never_parks(self):
        a, b = socket.socketpair()
        with a, b:
            self.tick = a.close
            r = clicker.handle(dict(op='click', mode='background', hwnd=7, x=100, y=200, size=[1920, 1080]), b)
        self.assertFalse(r['ok'])
        self.assertIn('断开', r['err'])
        self.assertEqual((self.messages, self.positions), ([], []))

    def test_expired_or_invalid_deadline_cannot_park(self):
        for value in (0, -1, False, '5', 0.1):
            with self.subTest(value=value):
                self.assertFalse(self.send(deadline=value)['ok'])
                self.assertEqual((self.messages, self.positions), ([], []))

    def test_long_suspend_does_not_deliver_expired_click(self):
        self.tick = lambda: setattr(self, 'now', self.now + 12)
        self.assertFalse(self.send()['ok'])
        self.assertEqual((self.messages, self.positions), ([], []))

    def test_stop_during_idle_wins_over_busy_mouse(self):
        self.keys[1] = 0x8000
        for stop in [lambda: self.keys.update({0x77: 0x8000}), self.stop.touch]:
            self.keys.pop(0x77, None)
            self.tick = stop
            self.assertEqual(self.send()['err'], 'F8')
        self.assertLess(self.now, 0.1)
        self.assertEqual((self.messages, self.positions), ([], []))

    def test_f8_during_hover_never_presses(self):
        self.after(MOVE, lambda: self.keys.update({0x77: 1}))
        self.assertEqual(self.send()['err'], 'F8')
        self.assertEqual([m for m, _, _ in self.mouse], [MOVE])

    def test_replaced_window_after_down_never_receives_cleanup(self):
        self.after(DOWN, lambda: setattr(self, 'h', 9))
        r = self.send()
        self.assertTrue(r['uncertain'])
        self.assertEqual(self.messages[-1][0], DOWN)
        self.assertEqual({c.args[0] for c in self.u.PostMessageW.call_args_list}, {7})

    def test_stop_during_final_positioning_releases_last_completed_drag_step(self):
        def position(x, y):
            if (x, y) == (540, 236):
                self.stop.touch()
            return self.place(x, y)
        self.u.SetCursorPos.side_effect = position
        r = self.send('drag')
        self.assertTrue(r['uncertain'])
        self.assertEqual(self.mouse[-2:], [(MOVE, 1, (210, 90)), (UP, 0, (210, 90))])

    def test_stop_during_drag_only_releases(self):
        self.after(DOWN, self.stop.touch)
        r = self.send('drag')
        self.assertEqual(r['err'], 'F8')
        self.assertTrue(r['uncertain'])
        self.assertEqual([m for m, _, _ in self.mouse], [MOVE, DOWN, UP])
        self.assertEqual(self.mouse[-1][2], (100, 200))


class ProtocolTests(InputTests):
    def setUp(self):
        super().setUp()
        self.replace(act, 'MODE', 'background')
        self.replace(capture, 'find_window', lambda: 7)
        self.replace(capture, 'client_rect', lambda h: BOX)
        self.replace(capture, 'last_size', None)
        self.u.GetForegroundWindow.return_value = 42

    def exchange(self, server, client):
        # A local pair, never the installed helper on 47321.
        a, b = socket.socketpair()
        a.settimeout(2)
        b.settimeout(2)
        connect = self.replace(act.socket, 'create_connection', Mock(return_value=a))

        def respond():
            with b:
                result = server(b)
                if result is not None:
                    b.sendall(json.dumps(result).encode())

        with a, ThreadPoolExecutor(max_workers=1) as pool:
            f = pool.submit(respond)
            try:
                return client()
            finally:
                if not connect.called:
                    a.close()
                connect.assert_called_once()
                f.result()

    def test_mode_defaults_and_front_wire_format(self):
        self.assertEqual(act.mode_arg(['campaign.py', '--one']), 'front')
        self.assertEqual(act.mode_arg(['--input=background']), 'background')
        self.assertEqual(act.mode_arg(['--input=post']), 'front')
        self.replace(act, 'MODE', 'front')

        def front(s):
            self.assertEqual(json.loads(s.recv(4096)), dict(op='click', x=10, y=20, size=[1920, 1080]))
            return dict(ok=True)
        self.assertTrue(self.exchange(front, lambda: act.act('click', 10, 20))['ok'])

    def test_ping_never_changes_mode(self):
        def ping(s):
            self.assertEqual(json.loads(s.recv(4096)), {'op': 'ping'})
            return dict(ok=True)
        self.assertTrue(self.exchange(ping, lambda: act.act('ping'))['ok'])

    def test_old_helper_only_receives_ping(self):
        def legacy(s):
            self.assertEqual(json.loads(s.recv(4096))['op'], 'ping')
            return dict(ok=True, fg=False, box=BOX, pos=OLD)
        with self.assertRaisesRegex(act.BackgroundInputError, '旧助手'):
            self.exchange(legacy, lambda: act.act('click', 10, 20))

    def test_helper_that_cannot_check_queued_focus_gets_no_input(self):
        def legacy(s):
            self.assertEqual(json.loads(s.recv(4096))['op'], 'ping')
            old = dict(json.loads(act.BG_READY), background=3)
            s.sendall(json.dumps(old).encode() + b'\n')
            self.assertEqual(s.recv(4096), b'')
        with self.assertRaises(act.BackgroundInputError):
            self.exchange(legacy, lambda: act.act('click', 10, 20))

    def test_different_installation_cannot_miss_our_stop_file(self):
        with patch.object(clicker, 'BG_READY', act.ready_message(self.stop.parent / 'old' / 'card.stop')), \
             patch.object(clicker, 'handle') as handle:
            with self.assertRaisesRegex(act.BackgroundInputError, '运行目录'):
                self.exchange(clicker.request, lambda: act.act('click', 10, 20))
            handle.assert_not_called()

    def test_old_client_cannot_replay_uncertain_background_results(self):
        with patch.object(clicker, 'handle') as handle:
            peer = Mock()
            peer.recv.return_value = b'{"op":"click","mode":"background","x":10,"y":20}'
            self.assertFalse(clicker.request(peer)['ok'])
            handle.assert_not_called()

    def test_missing_or_invalid_game_foreground_never_reaches_input(self):
        for extra in ({}, {'game_foreground': 'false'}, {'game_foreground': 0}):
            with self.subTest(extra=extra), patch.object(clicker, 'bg_input', return_value=dict(ok=True)) as bg:
                a, b = socket.socketpair()
                with a, b, ThreadPoolExecutor(max_workers=1) as pool:
                    a.settimeout(2)
                    b.settimeout(2)
                    task = pool.submit(clicker.request, b)
                    a.sendall(json.dumps(act.BG_HELLO).encode())
                    with a.makefile('rb') as stream:
                        self.assertEqual(stream.readline(4096), act.BG_READY)
                    payload = dict(op='click', mode='background', hwnd=7, x=10, y=20,
                                   size=[1920, 1080], deadline=time.monotonic() + 8, **extra)
                    a.sendall(json.dumps(payload).encode() + b'\n')
                    self.assertFalse(task.result()['ok'])
                bg.assert_not_called()

    def test_new_helper_uses_same_connection_and_keeps_logical_coordinates(self):
        self.replace(capture, 'client_rect', lambda h: dict(BOX, width=1280, height=720))
        earliest = time.monotonic() + act.BG_TIMEOUT
        def receive(s):
            self.assertEqual(json.loads(s.recv(4096)), act.BG_HELLO)
            s.sendall(act.BG_READY)
            with s.makefile('rb') as stream:
                payload = json.loads(stream.readline(4096))
            self.assertIn('deadline', payload)
            self.assertTrue(earliest <= payload.pop('deadline') <= time.monotonic() + act.BG_TIMEOUT)
            self.assertEqual(payload, dict(op='drag', mode='background', hwnd=7, game_foreground=False,
                             x=960, y=540, x2=1800, y2=900, size=[1280, 720]))
            return dict(ok=True, mode='background')
        self.assertTrue(self.exchange(receive, lambda: act.act('drag', 960, 540, 1800, 900))['ok'])

    def test_background_start_clears_delayed_restore_before_first_frame(self):
        kernel = Mock()
        kernel.CreateMutexW.return_value = 1
        kernel.GetLastError.return_value = 0
        self.replace(clicker, '_saved', dict(hwnd=123, pos=OLD, t=0))
        seen = []
        def first_frame():
            seen.append(clicker._saved['hwnd'])
        with patch.object(ctypes.windll, 'kernel32', kernel), patch.object(campaign, 'root', self.stop.parent), \
             patch.object(campaign.sys, 'argv', ['card', '--input=background']), \
             patch.object(campaign, 'log'), patch.object(campaign, '_main', side_effect=first_frame):
            self.exchange(clicker.request, campaign.main)
        self.assertEqual(seen, [None])
        self.u.SetCursorPos.assert_not_called()
        self.u.SetForegroundWindow.assert_not_called()
        self.u.PostMessageW.assert_not_called()

    def test_gui_stop_while_child_is_starting_survives_initialization(self):
        kernel = Mock()
        kernel.CreateMutexW.return_value = 1
        kernel.GetLastError.return_value = 0
        self.stop.touch()
        with patch.object(ctypes.windll, 'kernel32', kernel), patch.object(campaign, 'root', self.stop.parent), \
             patch.object(campaign.sys, 'argv', ['card', '--input=background', '--stop-armed']), \
             patch.object(campaign, 'log') as log, patch.object(campaign, 'watchdog'), \
             patch.object(campaign.look, 'look', return_value=([dict(t='领取奖励')],)) as read:
            campaign.main()
        read.assert_not_called()
        log.assert_called_with('F8 停止')

    def test_background_handshake_disarms_previous_focus_restore(self):
        self.replace(clicker, '_saved', dict(hwnd=123, pos=OLD, t=0))
        pending = []
        def check():
            pending.append(clicker._saved['hwnd'])
        with patch.object(clicker, 'bg_input', return_value=dict(ok=True, mode='background')), \
             patch.object(act, 'check_stop', side_effect=check):
            self.exchange(clicker.request, lambda: act.act('click', 10, 20))
        self.assertIsNone(pending[-1])

    def queued_action(self, op, initial, queued):
        self.u.GetForegroundWindow.return_value = initial
        here = [OLD]
        now = [0.0]
        def read(ptr):
            ptr._obj.x, ptr._obj.y = here[0]
            return 1
        def park(x, y):
            here[0] = (x, y)
            return 1
        def sleep(dt):
            now[0] += dt
        self.u.GetCursorPos.side_effect = read
        self.u.SetCursorPos.side_effect = park
        self.replace(clicker, 'time', SimpleNamespace(sleep=sleep, monotonic=lambda: now[0]))
        def respond(s):
            self.assertTrue(s.recv(1, socket.MSG_PEEK))
            self.u.GetForegroundWindow.return_value = queued
            return clicker.request(s)
        args = (100, 200, 200, 300) if op == 'drag' else (100, 200)
        return self.exchange(respond, lambda: act.act(op, *args))

    def test_game_takes_focus_in_queue_before_helper_reads_request(self):
        for op in ('click', 'drag', 'move'):
            with self.subTest(op=op):
                with self.assertRaisesRegex(act.BackgroundInputError, '焦点'):
                    self.queued_action(op, 42, 7)
                self.u.SetCursorPos.assert_not_called()
                self.u.PostMessageW.assert_not_called()

    def test_queue_allows_switch_between_other_apps_and_unchanged_game(self):
        for initial, queued in ((42, 99), (42, 42), (7, 7)):
            with self.subTest(initial=initial, queued=queued):
                self.u.PostMessageW.reset_mock()
                self.assertTrue(self.queued_action('click', initial, queued)['ok'])
                mouse = [c.args[1] for c in self.u.PostMessageW.call_args_list if c.args[1] in (MOVE, DOWN, UP)]
                self.assertEqual(mouse, [MOVE, DOWN, UP])

    def test_transient_game_focus_while_waiting_for_hello_invalidates_request(self):
        foreground = [42]
        seen = Event()
        def active():
            current = foreground[0]
            if current == 7:
                seen.set()
            return current
        self.u.GetForegroundWindow.side_effect = active
        def server(s):
            self.assertEqual(json.loads(s.recv(4096)), act.BG_HELLO)
            foreground[0] = 7
            seen.wait(0.5)
            foreground[0] = 42
            try:
                s.sendall(act.BG_READY)
                self.assertEqual(s.recv(4096), b'')
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
        with self.assertRaisesRegex(act.BackgroundInputError, '焦点'):
            self.exchange(server, lambda: act.act('click', 10, 20))
        self.assertTrue(seen.is_set())

    def test_focus_change_after_client_send_is_rejected_by_helper(self):
        def deliver(cmd, peer):
            self.u.GetForegroundWindow.return_value = 7
            return clicker.bg_input(cmd['op'], cmd, peer)
        with patch.object(clicker, 'handle', side_effect=deliver), self.assertRaisesRegex(act.BackgroundInputError, '焦点'):
            self.exchange(clicker.request, lambda: act.act('click', 10, 20))
        self.u.SetCursorPos.assert_not_called()
        self.u.PostMessageW.assert_not_called()

    def test_time_behind_the_handshake_counts_toward_expiry(self):
        now = [500.0]
        def stalled(s):
            def delayed_handle(cmd, peer):
                now[0] += 9.0
                return clicker.bg_input(cmd['op'], cmd, peer)
            with patch.object(clicker, 'handle', side_effect=delayed_handle):
                return clicker.request(s)
        with patch('time.monotonic', side_effect=lambda: now[0]), \
             patch('time.sleep', side_effect=lambda t: now.__setitem__(0, now[0]+t)), \
             self.assertRaises(act.BackgroundInputError):
            self.exchange(stalled, lambda: act.act('click', 10, 20))
        self.u.SetCursorPos.assert_not_called()
        self.u.PostMessageW.assert_not_called()

    def test_expired_handshake_never_sends_an_action(self):
        now = [0]
        sent = []
        def waiting(s):
            self.assertEqual(json.loads(s.recv(4096))['op'], 'ping')
            now[0] += 9
            s.sendall(act.BG_READY)
            sent.append(s.recv(4096))
        with patch('time.monotonic', side_effect=lambda: now[0]), self.assertRaises(act.BackgroundInputError):
            self.exchange(waiting, lambda: act.act('click', 10, 20))
        self.assertEqual(sent, [b''])

    def test_stopped_while_queued_never_sends_input(self):
        def waiting(s):
            self.assertEqual(json.loads(s.recv(4096))['op'], 'ping')
            self.stop.touch()
            s.sendall(act.BG_READY)
            self.assertEqual(s.recv(4096), b'')
        with self.assertRaisesRegex(SystemExit, 'F8'):
            self.exchange(waiting, lambda: act.act('move', 10, 20))

    def test_lost_reply_is_not_a_regular_socket_error(self):
        def disconnected(s):
            with patch.object(clicker, 'bg_input', return_value=dict(ok=True, mode='background')):
                clicker.request(s)  # close after executing, without replying
        with self.assertRaisesRegex(act.BackgroundInputError, '结果不确定'):
            self.exchange(disconnected, lambda: act.act('click', 10, 20))

    def campaign_step(self, reply):
        page = [dict(t='点击任意处继续')]
        with patch.object(campaign, 'f8', side_effect=[False, True]), patch.object(campaign, 'log') as log, \
             patch.object(campaign, 'watchdog'), patch.object(campaign.look, 'look', return_value=(page,)), \
             patch.object(campaign, 'nap') as nap, patch.object(campaign.os, 'utime'), \
             patch.object(clicker, 'bg_input', return_value=dict(mode='background', ok=False, **reply)) as bg:
            self.exchange(clicker.request, campaign._main)
        self.assertEqual(bg.call_count, 1)
        return log.call_args.args, nap.call_count

    def test_uncertain_result_stops_campaign_before_transient_matching(self):
        args, naps = self.campaign_step(dict(err='按下后鼠标被接管', uncertain=True))
        self.assertEqual(args[0], 'STOP')
        self.assertIn('结果不确定', str(args[1]))
        self.assertEqual(naps, 0)

    def test_background_timeout_does_not_restart_game_decisions(self):
        args, naps = self.campaign_step(dict(err='鼠标正在使用，未点击', retryable=True))
        self.assertEqual(args[0], 'STOP')
        self.assertEqual(naps, 0)

    def test_stop_from_helper_stops_campaign(self):
        args, naps = self.campaign_step(dict(err='F8'))
        self.assertIn('F8', ' '.join(map(str, args)))
        self.assertEqual(naps, 0)


class ForegroundTests(InputTests):
    def test_position_read_failure_does_not_interrupt_foreground_release(self):
        for op in ['click', 'drag']:
            with self.subTest(op=op):
                box = dict(BOX, left=0, top=0)
                self.u.GetCursorPos.side_effect = [1, 0] + [1] * 15
                with patch.object(clicker, 'game', return_value=(7, box, True)), \
                     patch.object(clicker, 'send', return_value=1) as send, \
                     patch.object(clicker, 'touch'), patch.object(clicker.time, 'sleep'):
                    r = clicker.handle(dict(op=op, x=0, y=0, x2=0, y2=0))
                self.assertTrue(r['ok'])
                self.assertEqual([c.args for c in send.call_args_list], [(2,), (4,)])

    def test_background_fails_closed_if_cursor_position_unavailable(self):
        self.u.GetCursorPos.return_value = 0
        with patch.object(clicker, 'game', return_value=(7, BOX, False)):
            r = clicker.handle(dict(op='click', mode='background', hwnd=7, x=1, y=2, size=[1920, 1080]))
        self.assertFalse(r['ok'])
        self.u.SetCursorPos.assert_not_called()
        self.u.PostMessageW.assert_not_called()


if __name__ == '__main__':
    unittest.main()
