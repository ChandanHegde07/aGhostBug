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

The project includes the simulated controller, five safety rules, random
testing, a sequence minimizer, and planted bugs for evaluation. The Groq agent
search is in progress; verified patch generation is future work.

Needs Python 3.8+. No external packages.

    python -m unittest              # check rules and controller
    python main.py                  # random testing baseline (10 trials x 1000 runs)
    python main.py --budget 100 --trials 30
    python main.py --replay results/failures.json

## Layout
- base_ghostbug/controller.py     simulated controller
- base_ghostbug/oracles.py        five safety rules
- base_ghostbug/simulator.py      virtual-time simulator and state coverage
- base_ghostbug/random_tester.py  random baseline
- base_ghostbug/agent.py          Groq agent and discovery loop
- base_ghostbug/repair.py         temporary-copy patch verification
- run_discovery_trial.py          one agent/random comparison
- run_repair.py                   print a verified repair diff for review
- results/                  baseline.csv and example failing sequences

Set `GROQ_API_KEY` in the environment or in the ignored `.env` file. Set
`GROQ_MODEL` there or use `--model` to choose a model. Run one small trial with
`python3 run_discovery_trial.py`; by default, both methods get 5 simulation
runs and a maximum sequence length of 8. The agent does not receive controller
code, planted bug names, or tests.

To propose a repair, use `python3 run_repair.py --failures results/failures.json
--rule R4_signal_loss`. The loop minimizes the failure, asks Groq for a
controller-only source patch, checks the original and nearby timings, runs the
unchanged tests and paired random sequences in timed subprocesses, and prints
the diff. It never edits the working controller; review and approve the diff
before applying it.

Run the repair-loop fake-LLM checks with `python3 -m unittest checks.repair_loop`.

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
- The discovery agent does not see controller code. The repair step receives it
  so it can propose a controller-only patch.
- The original five bugs are shallow. The three added timing bugs require the
  ordered sequences above and were not found in the measured random campaigns.
- The obstacle sensor covers the front window only.
- Failing sequences here are not minimized.
- The timing limits are illustrative, not taken from a standard.

## Next
Minimizer, harder bugs, coverage-guided random baseline, LLM agent, repair loop.
