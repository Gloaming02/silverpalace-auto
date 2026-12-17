#!/bin/sh
# Priority order (2026-12-16 23:45): A answers Q1/Q2, B answers Q3, C the rest. Prices from shop_params.json.
B=value_h6r25+thrift_cap
A="$B"
for r in 1 2 3 4 6 8 10; do A="$A $B#inj=双射之冠@$r"; done
for r in 1 2 4 6 8; do A="$A $B#inj=饱和集@$r"; done
A="$A $B#inj=双射之冠@2;nogrow=双射之冠 $B#inj=饱和集@2;nogrow=饱和集 $B#inj=双射之冠@2;inj=饱和集@2"
python experiments.py --seeds 50000:50600 --presets afu rose --shops structured --policies $A --jobs 30 --skip results/growth_e1_part1_valid.csv --out results/growth_e1_A.csv > results/growth_e1_A.log 2>&1
A="$B#log=1 $B#ban=双射之冠,饱和集;log=1 $B#force=双射之冠,饱和集;log=1 $B#seek=3:0:6;log=1 $B#seek=5:0:6;log=1"
python experiments.py --seeds 51000:54000 --presets afu rose --shops structured --policies $A --jobs 30 --out results/growth_e2.csv > results/growth_e2.log 2>&1
A=""
for r in 1 2 4; do A="$A $B#inj=苦修@$r"; done
for e in 恐惧 狡猾 愉悦 宿命; do A="$A $B#inj=双射之冠@2::$e"; done
A="$A $B#inj=双射之冠@2:10"
for r in 2 4 8; do A="$A $B#coin=$r:5"; done
python experiments.py --seeds 50000:50600 --presets afu rose --shops structured --policies $A --jobs 30 --skip results/growth_e1_part1_valid.csv --out results/growth_e1_C.csv > results/growth_e1_C.log 2>&1
A="$B#seek=3:5:3;log=1 $B#seek=5:10:4;log=1"
python experiments.py --seeds 51000:54000 --presets afu rose --shops structured --policies $A --jobs 30 --out results/growth_e2_C.csv > results/growth_e2_C.log 2>&1
echo ALL_DONE
