import random
from .simulator import run

EVENTS = ["driver_up", "driver_down", "driver_stop", "rear_up", "rear_down", "rear_stop",
          "child_lock_on", "child_lock_off", "remote_close", "remote_stop", "signal_lost",
          "signal_back", "rain_on", "rain_off", "obstacle_on", "obstacle_off",
          "reboot", "park", "drive"]
GAPS = [10, 50, 100, 200, 300, 600, 1000, 2000, 4000]


def random_sequence(rng, max_len=12):
    t, seq = 0, []
    for _ in range(rng.randint(2, max_len)):
        t += rng.choice(GAPS)
        seq.append((t, rng.choice(EVENTS)))
    return seq


def campaign(budget, seed, bugs, max_len=12):
    """Returns {rule: {"run": n, "sequence": [...]}} for the first failure of each rule."""
    rng, found = random.Random(seed), {}
    for n in range(1, budget + 1):
        seq = random_sequence(rng, max_len)
        for rule in run(seq, bugs):
            found.setdefault(rule, {"run": n, "sequence": seq})
    return found
