#!/bin/sh
# Phase D (added 2026-12-17 00:2x): dual-core search variants, same seeds as phase B (paired). Starts when B is done.
while ! grep -q "^done" results/growth_e2.log 2>/dev/null; do sleep 60; done
B=value_h6r25+thrift_cap
A="$B#seek=5:0:6:6:ss;log=1 $B#seek=5:0:6:2:both;log=1 $B#seek=3:0:6:2:both;log=1"
python experiments.py --seeds 51000:54000 --presets afu rose --shops structured --policies $A --jobs 30 --out results/growth_e2_D.csv > results/growth_e2_D.log 2>&1
echo D_DONE
