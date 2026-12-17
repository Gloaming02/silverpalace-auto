#!/bin/sh
# Validation (2026-12-17): frozen parameters (results/release_params.json), fresh seeds 72000-72599.
python release_eval.py --seeds 72000:72600 --presets afu rose erge --arms A B BE C_s C_n D_s D_n E_s E_n F_s --jobs 30 --out results/release_valid.csv > results/release_valid.log 2>&1
echo VALID_DONE
