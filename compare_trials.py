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
    parser.add_argument("--baseline-field", choices=["new_loss_round", "lost", "buy_only"], default="new_loss_round")
    parser.add_argument("extra")
    parser.add_argument("--reference", help="also compare losses against another extra policy")
    args = parser.parse_args()
    baseline = read_results(args.mc, args.baseline_field)
    candidate = read_results(args.extra, "lost")
    previous = {}
    if args.reference:
        reference = read_results(args.reference, "lost")
        previous = {p: set(seeds) for p, _, seeds in compare(baseline, reference)}
    for plays, stats, seeds in compare(baseline, candidate):
        print(plays, stats, "lost previously won seeds", seeds)
        if previous:
            print("recovered regressions", sorted(previous[plays].difference(seeds)),
                  "new regressions", sorted(set(seeds) - previous[plays]))
