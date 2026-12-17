"""E_s shop UI. Only sell a verified instance at a verified price."""
import os
import re
import time

import advise
import auto
import game
import look
import market
import pilot
from es_value import ValueShop, TARGETS, MODELED

SLOTS = [(857, 476), (1397, 476), (857, 698), (1397, 698)]
REROLL = (748, 967)
ALIAS = {'李生之冠': '孪生之冠', '烟中拉格': '烟熏拉格'}


def parse_slot(ls, x, y):
    names = [re.sub('[^一-鿿]', '', l['t']) for l in ls
             if abs(l['cx'] - (x - 211)) <= 55 and abs(l['cy'] - (y - 167)) <= 12]
    name = names[0] if len(names) == 1 else ''
    name = ALIAS.get(name, name)
    if name not in MODELED and name not in market.LAGER:
        return None
    desc = ''.join(l['t'].replace(' ', '') for l in ls
                   if x - 294 < l['cx'] < x + 80 and y - 150 < l['cy'] < y - 42)
    if name in market.LAGER and ('提升' not in desc or market.LAGER[name][0] not in desc):
        return None
    local, full = auto.price((x, y)), pilot.displayed_price(ls, x, y)
    if full and local not in (99, full):
        return None
    price = full or local
    if price is None or not 1 <= price <= 18:
        return None
    return dict(name=name, price=price, desc=desc)


def stable_money():
    a = game.money(); time.sleep(.3); b = game.money()
    return a if a == b and a is not None and 0 <= a <= 150 else None

def knower_slot_y(ls):
    lab = next((l for l in ls if '知情者' in l['t'] and l['cx'] < 500 and l['cy'] < 400), None)
    return (lab['cy'] + 48) if lab else None


PITCH = 55        # knower list pitch (measured 2026-12-17: centres ~280, 335, 390, 445, 495, 550 at 6 slots)


def sell_price_crop(b):
    """Digit left of the 出售 label (coin icon, then the number at ~cx-69), read like auto.price."""
    from PIL import Image, ImageOps
    path = os.path.join(os.environ.get('TEMP', '.'), 'sp_sell_price.png')
    with Image.open(look.SHOT) as frame:
        roi = frame.crop((b['cx'] - 84, b['cy'] - 14, b['cx'] - 52, b['cy'] + 14))
    gray = ImageOps.autocontrast(roi.convert('L'))
    gray.resize((gray.width * 5, gray.height * 5), Image.Resampling.LANCZOS).save(path)
    lines = look.ocr(path, 'en-US')
    if len(lines) == 1 and re.fullmatch(r'[0-9]|1[0-9]', lines[0]['t'].strip()):
        return int(lines[0]['t'].strip())
    return None



def sale_button(pop, y, name):
    text = ''.join(l['t'].replace(' ', '') for l in pop)
    if market.sale_status({'desc': text}) is False:
        return None
    buttons = [l for l in pop if abs(l['cx']-511) < 24 and abs(l['cy']-y) <= 26
               and l['t'].strip() in ('出售', '卖出')]
    if len(buttons) != 1:
        return None
    btn = buttons[0]
    titles = [l['t'].replace(' ', '') for l in pop if abs(l['cx']-548) < 40
              and abs(l['cy']-btn['cy']-43) < 13]
    return btn if titles == [name] else None


def sell_knower(st, i, money, item_price):
    k = st['knowers'][i]
    name = k['name']
    expected = ValueShop.refund(k)
    if expected is None or money + expected < item_price:
        return False
    ls = look.look()[0]
    y0 = knower_slot_y(ls)
    if y0 is None or not 245 <= y0 <= 310:
        return False
    for j in sorted(range(len(st['knowers'])), key=lambda j: abs(j-i)):
        y = y0 + j * PITCH
        pilot.click(340, y, 1.0)
        lines = look.look()[0]
        pop = [l for l in lines if 400 < l['cx'] < 610 and y-75 < l['cy'] < y+230]
        btn = sale_button(pop, y, name)
        if btn:
            prices = [int(l['t'].strip().lstrip('+')) for l in pop if abs(l['cx']-442) < 20
                      and abs(l['cy']-btn['cy']) < 18 and re.fullmatch(r'\+?\d{1,2}', l['t'].strip())]
            shown = prices[0] if len(prices) == 1 else sell_price_crop(btn)
            if shown == expected:
                pilot.click(btn['cx'], btn['cy'], 1.3)
                after = pilot.settled_balance(money + shown)
                t = pilot.text(look.look()[0])
                count = re.search(r'知情者(\d+)/(\d+)', t)
                if after != money + shown or not count or int(count[1]) != len(st['knowers'])-1:
                    raise SystemExit('出售结果未确认，停止')
                st['knowers'].pop(i)
                if name in st.get('owned', []):
                    st['owned'].remove(name)
                pilot.save(st)
                pilot.log('出售', name, '返还', shown, '余额', after)
                return True
        pilot.click(1700, 160, .8)
        ls = look.look()[0]
        if not ready(ls) or any(l['t'].strip() in ('出售','卖出') for l in ls):
            raise SystemExit('出售弹窗未关闭，停止')
        if btn:
            break
    pilot.log('取消换卡，名称或售价未确认', name)
    return False


def ready(ls):
    t = pilot.text(ls)
    return ('桌边服务' in t and '领取' not in t and '确认' not in t
            and any(l['t'].replace(' ', '') == '下一回合' and abs(l['cx']-1203) < 25
                    and abs(l['cy']-967) < 20 for l in ls))


def shop(st):
    rnd = int(st['cur_round'].split('/')[0])
    rerolls = 0
    for step in range(12):
        pilot.check()
        ls = look.look()[0]
        if not ready(ls):
            return False
        count = re.search(r'知情者(\d+)/(\d+)', pilot.text(ls))
        if not count:
            pilot.log('知情者数量未确认，跳过交易')
            return True
        n, slots = map(int, count.groups())
        if n == len(st['knowers'])+1 and st.get('pending'):
            st['knowers'].append(st['pending'])
            st['pending'] = None
        if n != len(st['knowers']) or not n <= slots <= 9 or not slots:
            pilot.log('知情者数量不符，跳过交易')
            return True
        st['slots'] = slots
        pilot.save(st)
        money = stable_money()
        if money is None:
            money = stable_money()
        if money is None:
            return False
        items = [parse_slot(ls, *xy) for xy in SLOTS]
        policy = ValueShop(st, money, rnd, TARGETS)
        kind, slot, i = policy.choose(items, rerolls)
        pilot.log('E_s商店', money, [(a['name'],a['price']) for a in items if a], kind)
        if kind == 'leave':
            return True
        if kind == 'reroll':
            if not any(l['t'].strip() == '更换' and abs(l['cx']-748)<25 and abs(l['cy']-967)<25 for l in ls):
                return True
            pilot.click(*REROLL, 1.55)
            if stable_money() != money - 4 - rerolls:
                pilot.log('更换未确认')
                return False
            rerolls += 1
            continue
        item = items[slot]
        x, y = SLOTS[slot]
        if kind == 'swap':
            if not sell_knower(st, i, money, item['price']):
                return ready(look.look()[0])
            money = stable_money()
        ls = look.look()[0]
        if not ready(ls) or money is None or money < item['price']:
            return False
        verify = parse_slot(ls, x, y)
        if not verify or verify['name'] != item['name'] or verify['price'] != item['price']:
            pilot.log('购买前核对失败', item['name'])
            return False
        rec = None if item['name'] in market.LAGER else policy.rec_for(item)
        st['pending'] = rec
        pilot.save(st)
        pilot.click(x, y, 1.25)
        after = pilot.settled_balance(money - item['price'])
        if after != money - item['price']:
            pilot.log('交易待核实', money, item['name'], item['price'], after)
            return False
        if rec:
            st['knowers'].append(rec)
        else:
            h, b, r = market.LAGER[item['name']]
            a, c = st['levels'].get(h, advise.BASE[h])
            st['levels'][h] = [a+b, c+r]
        st['pending'] = None
        st.setdefault('owned', []).append(item['name'])
        pilot.save(st)
        pilot.log('买入', item['name'], item['price'], after, rec)
    return ready(look.look()[0])
