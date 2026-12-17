"""Read-only purchase and resale sampling. Run with the pilot stopped."""
import argparse
import json
from pathlib import Path
import re
import time


def snapshot():
    import game
    import look
    readings = []
    for _ in range(2):
        text = re.sub(r'\s+', '', ''.join(line['t'] for line in look.look()[0]))
        match = re.search(r'知情者(\d)[/／](\d)', text)
        if not match or '桌边服务' not in text or '下一回合' not in text:
            raise ValueError('请回到商店主界面，关闭弹窗')
        money = game.money()
        count, slots = map(int, match.groups())
        if money is None or not 0 <= money <= 150 or not count <= slots:
            raise ValueError('余额或持有数异常')
        readings.append((money, count, slots))
    if readings[0] != readings[1]:
        raise ValueError('两次读数不一致')
    return readings[0]


def measure(before_buy, after_buy, before_sale, after_sale):
    a, b, c, d = before_buy, after_buy, before_sale, after_sale
    if len({x[2] for x in (a,b,c,d)}) != 1:
        raise ValueError('容量变化')
    if b[1] != a[1]+1 or d[1] != c[1]-1:
        raise ValueError('持有数变化不符')
    cost, refund = a[0]-b[0], d[0]-c[0]
    if cost <= 0 or refund < 0:
        raise ValueError('交易余额变化异常')
    return dict(cost=cost, refund=refund, ratio=refund/cost)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('name', help='手动核实的知情者名称')
    p.add_argument('--out', type=Path, default=Path('sale_samples.jsonl'))
    args = p.parse_args()
    print('仅记录。请使用独立手动局，关闭自动脚本。每笔交易前后不要夹杂其他操作。')
    data = dict(name=args.name, source='manual', started=time.time())
    for stage, label in [('before_buy','购买前'), ('after_buy','刚买入后'),
                         ('before_sale','卖出同一张卡前'), ('after_sale','刚卖出后')]:
        while True:
            cmd = input(f'{label}，商店界面稳定后按回车。不可卖输入 lock，取消输入 q > ')
            if cmd == 'q':
                return
            if cmd == 'lock' and stage == 'before_sale':
                data['status'] = 'manual_unsellable'
                break
            if cmd:
                continue
            try:
                data[stage] = snapshot()
                print('余额、持有数、容量', data[stage])
                break
            except ValueError as e:
                print(e)
        if 'status' in data:
            break
    else:
        data.update(measure(data['before_buy'], data['after_buy'],
                            data['before_sale'], data['after_sale']))
        data['status'] = 'manual_sample'
    print(data)
    if input('卡名、读数和操作都正确时输入 y 保存 > ') == 'y':
        with args.out.open('a', encoding='utf8') as f:
            print(json.dumps(data, ensure_ascii=False), file=f)


if __name__ == '__main__':
    main()
