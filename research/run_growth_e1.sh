#!/bin/sh
# E1: injected growth knowers (mechanism), same seeds 50000-50599, both presets
B=value_h6r25+thrift_cap
A="$B"
for r in 1 2 3 4 6 8 10; do A="$A $B#inj=双射之冠@$r"; done
for r in 1 2 4 6 8; do A="$A $B#inj=饱和集@$r"; done
for r in 1 2 4; do A="$A $B#inj=苦修@$r"; done
A="$A $B#inj=双射之冠@2;nogrow=双射之冠 $B#inj=饱和集@2;nogrow=饱和集"
for e in 恐惧 狡猾 愉悦 宿命; do A="$A $B#inj=双射之冠@2::$e"; done
A="$A $B#inj=双射之冠@2:10 $B#inj=双射之冠@2;inj=饱和集@2"
for r in 2 4 8; do A="$A $B#coin=$r:5"; done
python experiments.py --seeds 50000:50600 --presets afu rose --shops structured --policies $A --jobs 30 --out results/growth_e1.csv
