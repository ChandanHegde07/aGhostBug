# GhostBug: baseline

Needs Python 3.8+. No external packages.

    python -m unittest              # check rules and controller
    python main.py                  # random testing baseline (10 trials x 1000 runs)
    python main.py --budget 100 --trials 30
    python main.py --replay results/failures.json

## Layout
- ghostbug/controller.py    body controller with five planted bugs (BUGS)
- ghostbug/oracles.py       five safety rules
- ghostbug/simulator.py     virtual-time simulator
- ghostbug/random_tester.py random baseline
- results/                  baseline.csv and example failing sequences

## Rules and planted bugs
| Rule | Requirement | Bug |
|---|---|---|
| R1 | Window must not keep closing on an obstacle for 100 ms | pinch_edge |
| R2 | Child lock stops rear-switch movement | lock_ongoing |
| R3 | No movement after reboot without a new command | reboot_resume |
| R4 | Remote movement stops within 500 ms of signal loss | remote_latency |
| R5 | Rain closes a parked car's windows within 10 s, unless the user intervenes, it reboots or an obstacle is present | lock_stops_rain |

## Notes for evaluation
- The LLM agent must not see controller.py, or it can read the bugs. Bug names give them away.
- All five bugs are shallow (two key events each) and random testing finds most of them
  quickly. Add harder bugs (3-5 ordered events, narrow timing) before comparing an agent.
- The obstacle sensor covers the front window only.
- Failing sequences here are not minimized.
- The timing limits are illustrative, not taken from a standard.

## Next
Minimizer, harder bugs, coverage-guided random baseline, LLM agent, repair loop.
