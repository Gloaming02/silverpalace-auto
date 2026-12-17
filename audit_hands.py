"""Audit action logs against the next observed scoreboard, without running the scorer."""
import argparse
import csv
import json
from pathlib import Path
import re

HAND = re.compile(
    r'(?:(?P<time>\d\d:\d\d:\d\d) )?'
    r'(?P<round>\d+/\d+) (?P<before>\d+) / (?P<target>\d+) 出弃 '
    r'(?P<plays>\d+) (?P<discards>\d+) (?P<hand>(?:[2-9TJQKA][MRSF] )+)'
    r'(?P<kind>\S+) (?P<predicted>\d+) (?P<action>play|discard) (?P<positions>\[.*?\])$')


def audit(lines):
    rows = []
    previous = None
    for line in lines:
        if re.search(r'开新局|重新挑战|胜利 \d+/|停止，结算|竞秘失败|通关，',line):
            previous = None
            continue
        match = HAND.fullmatch(line.strip())
        if not match:
            continue
        row = match.groupdict()
        for field in ('before','target','plays','discards','predicted'):
            row[field] = int(row[field])
        cards = row['hand'].split()
        row['hand'] = ' '.join(cards)
        indices = json.loads(row['positions'])
        valid = (1 <= len(indices) <= 5 and len(set(indices)) == len(indices)
                 and all(isinstance(i,int) and 1 <= i <= len(cards) for i in indices))
        row['chosen'] = ' '.join(cards[i-1] for i in indices) if valid else ''
        row['observed'] = row['delta'] = None
        if row['action'] == 'discard':
            row['predicted'] = None  # log shows best available play, not the discard score
        if (previous and previous['round'] == row['round'] and previous['target'] == row['target']
                and previous['action'] == 'play' and previous['plays'] == row['plays']+1
                and previous['discards'] == row['discards'] and row['before'] > previous['before']):
            previous['observed'] = row['before']-previous['before']
            previous['delta'] = previous['observed']-previous['predicted']
        previous = row
        rows.append(row)
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('log',type=Path)
    p.add_argument('--csv',type=Path)
    args=p.parse_args()
    rows=audit(args.log.read_text(encoding='utf-8-sig',errors='replace').splitlines())
    checked=[r for r in rows if r['observed'] is not None]
    print(dict(actions=len(rows), checked=len(checked), differences=sum(r['delta']!=0 for r in checked),
               invalid_indices=sum(not r['chosen'] for r in rows)))
    if args.csv and rows:
        with args.csv.open('w',newline='',encoding='utf-8-sig') as f:
            writer=csv.DictWriter(f,fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)


if __name__=='__main__':
    main()
