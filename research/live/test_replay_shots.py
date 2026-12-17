"""Regression test: replay today's saved live sell/calibration screenshots (41 cases, ~1 min, no game needed).
Run before changing any sell / popup / name / price / slot code:  python -X utf8 test_replay_shots.py
Full shop replay (394 cases, ~10 min):  python -X utf8 replay_shots.py run
  Known: 2 shop screens read differently from live (强盜->强盗 is a better read now; 博爱 price unread on the
  saved JPEG -> no buy). Neither is a sell case."""
import sys
import replay_shots as RS

res, fails = RS.run(['popup', 'after', 'list'], None)
bad = sum(v for (k, s), v in res.items() if s != 'ok')
print('PASS' if not bad else f'FAIL {bad}: see replay_results.json')
sys.exit(1 if bad else 0)
