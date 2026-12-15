"""Auto-progress: wraps pilot.py (which plays one run) with the menu flow between runs.
- win  : 结算 (never 红藤尽头) -> continue -> 跳过 (never claim) -> 退出 -> next difficulty -> 开始竞秘
- loss : 重新挑战 straight away (never claim)
- 行程不足/补充 popup: always 取消
- character fully cleared (已通关 3/3): stop and save char_done.png (arrow not verified yet)
Stops on F8, 5 losses in a row, or 6 consecutive errors. Log: auto.log"""
import ctypes, json, re, sys, time
from pathlib import Path
root = Path(__file__).resolve().parent; sys.path.insert(0, str(root))
import act, look, advise, pilot

log = pilot.log
def text(ls): return '|'.join(l['t'].replace(' ', '') for l in ls)
def btn(ls, name): return next((l for l in ls if l['t'].replace(' ', '') == name), None)
def click(x, y, wait=4): act.act('click', x, y); time.sleep(wait * 0.55)  # the loop re-reads the page anyway
def f8(): return ctypes.windll.user32.GetAsyncKeyState(0x77) & 0x8001

def probe(name, t):
    """Record a page once (screenshot + OCR text) so the stamina display can be read reliably later."""
    import shutil, os
    png = os.path.join(os.path.dirname(os.path.abspath(__file__)), f'probe_{name}.png')
    if os.path.exists(png): return
    shutil.copyfile(look.SHOT, png)
    with open(png.replace('.png', '.txt'), 'w', encoding='utf-8') as f: f.write(t)

def new_run():
    old = advise.load_state()
    st = dict(levels={}, knowers=[], seals=[], last_discards=3, max_disc=old.get('max_disc', 3),
              max_plays=old.get('max_plays', 3), slots=old.get('slots', 6), targets=old.get('targets', {}))
    cf = root / 'character.json'
    if cf.exists(): st.update(json.load(open(cf, encoding='utf-8')))  # e.g. no_face for a deck without J/Q/K
    pilot.save(st)

# fixed button centres (game client px), measured from screenshots: OCR only decides WHICH page, never where to click
FIX = {'挑战': (1680, 950), '开始竞秘': (1666, 986), '右箭头': (1844, 530), '结算': (699, 969), '跳过': (706, 989),
       '退出': (705, 989), '重新挑战': (1214, 989), '取消': (788, 763), '继续': (960, 900)}

def watchdog():
    """If auto.log is silent for 45 s, dump every thread's stack to hang_trace.txt and kick the main loop."""
    import threading, faulthandler, _thread, os
    lf = root / 'auto.log'
    def loop():
        while True:
            time.sleep(5)
            try: quiet = time.time() - os.path.getmtime(lf)
            except OSError: continue
            if quiet > 45:
                with open(root / 'hang_trace.txt', 'a', encoding='utf-8') as f:
                    f.write(time.strftime('\n== %H:%M:%S quiet %ds ==\n') % quiet); f.flush(); faulthandler.dump_traceback(f)
                log('卡住超过45秒，已记录位置，自动重来'); _thread.interrupt_main()
    threading.Thread(target=loop, daemon=True).start()

def main():
    losses = errors = 0; last = None
    claim = dict(tried=0.0, block=0.0)  # stamina: claim needs >=5; the game's own '行程不足' popup tells us when it is short
    log('自动推关开始（F8 停止）'); watchdog()
    while True:
        if f8(): return log('F8 停止')
        try:
            ls = look.look()[0]; t = text(ls)  # background capture: no need to pull the game forward
            if '补充' in t or '行程不足' in t:
                if time.time() - claim['tried'] < 20:  # our claim was refused: stamina < 5, stop trying for 30 min
                    claim['block'] = time.time() + 1800; log('体力不足，跳过领奖，30 分钟后再试')
                click(*FIX['取消'], 2); log('取消补充'); continue
            if '红藤尽头' in t and btn(ls, '结算'):
                log('通关，点结算'); last = 'win'; losses = 0; click(*FIX['结算'], 5); continue
            if '点击空白处继续' in t and '回合' not in t:
                click(*FIX['继续'], 3); continue
            if '领取奖励' in t:  # claim page: never claim (stamina-aware claiming is being learned, see probe)
                probe('reward', t)
                lost = '败' in t
                if lost:
                    losses += 1; last = 'loss'; log('失败', losses, '次，重新挑战')
                    if losses >= 5: return log('STOP 连续失败', losses)
                    new_run(); click(*FIX['重新挑战'], 5); continue
                b = btn(ls, '领取奖励')
                if b and time.time() > claim['block'] and time.time() - claim['tried'] > 20:  # one attempt per reward page
                    claim['tried'] = time.time(); log('领取奖励'); click(b['cx'], b['cy'], 4); continue
                log('跳过领奖'); click(*FIX['跳过'], 4); continue
            if btn(ls, '重新挑战') and btn(ls, '退出'):  # after claim/skip
                name = '重新挑战' if last == 'loss' else '退出'
                if last == 'loss': new_run()
                log('点', name); click(*FIX[name], 5); continue
            if '开始竞秘' in t:
                new_run(); log('开新局', re.search(r'难度\S{0,4}', t)[0] if re.search(r'难度\S{0,4}', t) else ''); click(*FIX['开始竞秘'], 6); continue
            if btn(ls, '挑战'):  # character page (OCR often garbles 已通关 into 已通）)
                if re.search(r'已通.?3[/／]3', t):  # character done: right arrow (1844,530) -> next character
                    for hop in range(8):  # skip every character that is already 3/3; stop at a locked one
                        click(*FIX['右箭头'], 3); ls2 = t2 = None
                        for _ in range(3):  # the slide animation can take a moment
                            ls2 = look.look()[0]; t2 = text(ls2)
                            if btn(ls2, '挑战') or re.search('未解锁|解锁条件', t2): break
                            time.sleep(1.5)
                        if re.search('未解锁|解锁条件', t2): return log('STOP 下一个角色未解锁，全部角色已打完')
                        if btn(ls2, '挑战') and not re.search(r'已通.?3[/／]3', t2): break
                    else:
                        from PIL import Image; Image.open(look.SHOT).save(root / 'char_done.png')
                        return log('STOP 切换下一个角色失败（看 char_done.png）')
                    log('角色全通，切到下一个角色', t2[:80]); continue
                json.dump(dict(no_face='没有人物' in t), open(root / 'character.json', 'w', encoding='utf-8'))  # character rules for the shop
                log('点挑战'); click(*FIX['挑战'], 5); continue
            pilot.run()  # in-game: plays until a menu page (or an error)
            errors = 0
        except SystemExit as e:
            if any(k in str(e) for k in ('鼠标', '前台', '失焦')):  # user moved the mouse / focus fight: transient
                log('等一下再点', str(e)[:60]); time.sleep(1.5); continue
            errors += 1; log('出错，重试', errors, e)
            if str(e) == 'F8' or errors >= 6: return log('STOP', e)
            time.sleep(2)
        except KeyboardInterrupt:  # from the watchdog: start the page loop over
            time.sleep(1); continue
        except Exception as e:
            import traceback; errors += 1; log('异常，重试', errors, repr(e)[:200], traceback.format_exc()[-600:].replace(chr(10), ' / '))
            if errors >= 6: return log('STOP 异常过多')
            time.sleep(2)

if __name__ == '__main__': main()
