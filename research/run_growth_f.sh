#!/bin/sh
# Phase F (2026-12-17): "what if we misread a card" - only the simulated game changes its rules, the bot does not.
# Seeds 55000-55599, both presets. Starts after phase E.
while ! grep -q "E_DONE" results/growth_e.out 2>/dev/null; do sleep 60; done
B=value_h6r25+thrift_cap
python experiments.py --seeds 55000:55600 --presets afu rose --shops structured r_sat2 r_sat0 r_ss2 r_nobonus --policies livefull "$B#log=1" "$B#seek=5:0:6:6:ss;log=1" --jobs 30 --out results/growth_rules.csv > results/growth_rules.log 2>&1
python experiments.py --seeds 55000:55600 --presets afu rose --shops structured --policies value_h6r25_nosell+thrift_cap --jobs 30 --out results/growth_rules_nosell.csv > results/growth_rules_nosell.log 2>&1
python experiments.py --seeds 55000:55600 --presets afu rose --shops structured r_sat2 r_sat0 --policies "$B#inj=饱和集@2" --jobs 30 --out results/growth_rules_inj_sat.csv > results/growth_rules_inj_sat.log 2>&1
python experiments.py --seeds 55000:55600 --presets afu rose --shops structured r_ss2 --policies "$B#inj=双射之冠@2" --jobs 30 --out results/growth_rules_inj_ss.csv > results/growth_rules_inj_ss.log 2>&1
echo F_DONE
