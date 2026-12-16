"""Pair evaluate_mc and evaluate_extra CSVs by configuration and seed."""
import argparse
import csv
from collections import Counter


def read_results(path, field):
    rows = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            key = int(row["plays"]), int(row["seed"])
            if key in rows:
                raise ValueError(f"duplicate trial {key} in {path}")
            rows[key] = int(row[field])
    if not rows:
        raise ValueError(f"no trials in {path}")
    return rows


def compare(before, after):
    if before.keys() != after.keys():
        raise ValueError("input configurations and seeds must match")
    for plays in sorted({key[0] for key in before}):
        changes = Counter()
        regressions = []
        for key in sorted(before):
            if key[0] != plays:
                continue
            a, b = before[key], after[key]
            changes["runs"] += 1
            changes["before"] += a == 0
            changes["after"] += b == 0
            changes["rescued"] += a > 0 and b == 0
            changes["earlier_loss"] += 0 < b < a
            if a == 0 and b > 0:
                regressions.append(key[1])
        yield plays, dict(changes), regressions


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mc")
    parser.add_argument("extra")
    args = parser.parse_args()
    baseline = read_results(args.mc, "new_loss_round")
    candidate = read_results(args.extra, "lost")
    for plays, stats, seeds in compare(baseline, candidate):
        print(plays, stats, "lost previously won seeds", seeds)
