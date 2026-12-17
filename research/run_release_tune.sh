#!/bin/sh
# Tuning (2026-12-17): seeds 71000-71199 only. Never used for the validation report.
python release_eval.py --seeds 71000:71200 --presets afu rose erge --arms D_n D_s E_n E_s F_n F_s --jobs 30 --out results/release_tune.csv > results/release_tune.log 2>&1
python release_eval.py --seeds 71000:71200 --presets afu rose erge --arms E_n E_s --set MARGIN=0.05 --jobs 30 --out results/release_tune_m05.csv > results/release_tune_m05.log 2>&1
echo TUNE_DONE
