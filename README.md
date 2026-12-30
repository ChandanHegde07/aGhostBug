# GhostBug: finding and fixing timing bugs

GhostBug studies timing bugs in simulated vehicle body software. Features such
as power windows, rain sensing, remote control, and child locks can work on
their own but conflict when events happen in a particular order. Signal loss,
an ECU reboot during window movement, and overlapping commands can all matter.

Manual tests can miss these cases, and random testing has a harder time as
event sequences get longer. GhostBug is intended to help an LLM agent find
these conflicts with fewer simulation runs than random testing, shrink a
failure to a short sequence that people can reproduce, and suggest a software
fix. Each suggested fix should be checked against the original failure and all
safety rules, so fixing one conflict does not create another.

The current project provides the simulated controller, five safety rules,
random testing, a sequence minimizer, and planted bugs for evaluation. It does
not yet include the LLM search or patch generation loop.

Needs Python 3.8+. No external packages.

    python -m unittest              # check rules and controller
    python main.py                  # random testing baseline (10 trials x 1000 runs)
    python main.py --budget 100 --trials 30
    python main.py --replay results/failures.json

## Layout
- ghostbug/controller.py    body controller with eight planted bugs (BUGS)
- ghostbug/oracles.py       five safety rules
- ghostbug/simulator.py     virtual-time simulator
- ghostbug/random_tester.py random baseline
- results/                  baseline.csv and example failing sequences

## Rules and planted bugs
| Rule | Requirement | Bug |
|---|---|---|
| R1 | Window must not keep closing on an obstacle for 100 ms | pinch_edge, pinch_rearm_race |
| R2 | Child lock stops rear-switch movement | lock_ongoing |
| R3 | No movement after reboot without a new command | reboot_resume, reboot_pending_race |
| R4 | Remote movement stops within 500 ms of signal loss | remote_latency |
| R5 | Rain closes a parked car's windows within 10 s, unless the user intervenes, it reboots or an obstacle is present | lock_stops_rain, rain_unlock_race |

The three timing bugs require these ordered event patterns:
- `pinch_rearm_race`: driver close, obstacle on, obstacle off, driver close, obstacle on; each gap is at most 20 ms.
- `reboot_pending_race`: remote close, signal loss, reboot; each gap is at most 20 ms.
- `rain_unlock_race`: rain on, child lock on, child lock off; each gap is at most 15 ms.

`ghostbug.minimizer.minimize(sequence, rule, bugs)` returns the minimized sequence,
original and final event counts, final event span in milliseconds, and simulator run count.

## Hard bug random campaign

Each bug was enabled alone for 10 deterministic trials of 1,000 runs with
`max_len=12`. None of the three was found in those 10,000 runs per bug.
Per-seed results are recorded in `results/harder_bug_rates.csv`.

## Notes for evaluation
- The LLM agent must not see controller.py, or it can read the bugs. Bug names give them away.
- The original five bugs are shallow. The three added timing bugs require the
  ordered sequences above and were not found in the measured random campaigns.
- The obstacle sensor covers the front window only.
- Failing sequences here are not minimized.
- The timing limits are illustrative, not taken from a standard.

## Next
Minimizer, harder bugs, coverage-guided random baseline, LLM agent, repair loop.
