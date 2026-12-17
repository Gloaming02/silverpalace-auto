#!/bin/sh
# waits for E1, then E1b (price-fixed reruns, separate file) and E2 (natural appearance / active search)
while ! grep -q "^done" results/growth_e1.log; do sleep 60; done
B=value_h6r25+thrift_cap
A=""
for r in 1 2 4 6 8; do A="$A $B#inj=饱和集@$r"; done
for r in 1 2 4; do A="$A $B#inj=苦修@$r"; done
A="$A $B#inj=饱和集@2;nogrow=饱和集 $B#inj=双射之冠@2;inj=饱和集@2"
python experiments.py --seeds 50000:50600 --presets afu rose --shops structured --policies $A --jobs 30 --out results/growth_e1_fixprice.csv > results/growth_e1_fixprice.log 2>&1
A="$B#log=1 $B#ban=双射之冠,饱和集;log=1 $B#force=双射之冠,饱和集;log=1 $B#seek=3:0:6;log=1 $B#seek=5:0:6;log=1 $B#seek=3:5:3;log=1 $B#seek=5:10:4;log=1"
python experiments.py --seeds 51000:54000 --presets afu rose --shops structured --policies $A --jobs 30 --out results/growth_e2.csv > results/growth_e2.log 2>&1
echo QUEUE_DONE
