"""Shadow mode: show what auto.py WOULD do on the current screen, without clicking or saving state.
Usage: python -I -X utf8 shadow.py        (brings the game to front first)"""
import ctypes, copy, json, sys, os, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.argv = ['shadow', '--no-wait']
u = ctypes.windll.user32
h = u.FindWindowW(None, 'SilverPalace  ') or u.FindWindowW(None, 'SilverPalace')
if h: u.keybd_event(0x12, 0, 0, 0); u.keybd_event(0x12, 0, 2, 0); u.SetForegroundWindow(h); time.sleep(0.4)
import auto, game, advise
clicks = []
def fake_act(*a): clicks.append(a)
auto.act = game.act = fake_act
auto.save = lambda st: None
auto.log = lambda *a: print('脚本:', *a)
real_sleep = time.sleep; time.sleep = lambda s: None
game.select = lambda idx: print('脚本: 选中', idx)
st = copy.deepcopy(advise.load_state())
kind, lines, t = auto.screen()
print('画面', kind)
try:
    if kind == 'hand': auto.do_hand(st, t)
    elif kind == 'shop': auto.shop_once(st)
    else: print(t[:300])
except SystemExit as e: print('脚本退出', e.code)
named = {game.PLAY_BTN: '出牌', game.DISC_BTN: '弃牌', (1203, 967): '下一回合', (748, 967): '刷新'}
print('脚本会点:', [named.get(tuple(c[1:3]), c) for c in clicks if c[0] == 'click'])
