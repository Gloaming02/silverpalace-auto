#!/bin/sh
# Phase E (2026-12-17): sensitivity of the ranking to shop assumptions. Starts after phase D. Seeds 54000-54599.
while ! grep -q "D_DONE" results/growth_d.out 2>/dev/null; do sleep 60; done
B=value_h6r25+thrift_cap
python experiments.py --seeds 54000:54600 --presets afu rose --shops structured s_core70 s_core130 s_edp15 s_edp32 --policies livefull "$B#log=1" "$B#seek=3:0:6;log=1" "$B#seek=5:0:6:6:ss;log=1" --jobs 30 --out results/growth_sens.csv > results/growth_sens.log 2>&1
echo E_DONE
