from .controller import Controller
from .oracles import RULES

TICK = 10


STATE_UNIVERSE_SIZE = 3 * 3 * 2 * 2 * 2


def _state_key(c, now):
    motion = {-1: "closing", 0: "stopped", 1: "opening"}
    return (f"front={motion[c.win['front'].motion]};rear={motion[c.win['rear'].motion]}"
            f";child_lock={'on' if c.child_lock else 'off'}"
            f";signal={'lost' if c.lost_at is not None else 'ok'}"
            f";booting={'yes' if now < c.boot_until else 'no'}")


def _simulate(sequence, bugs=(), collect_coverage=False):
    seq = sorted(sequence, key=lambda e: e[0])
    c, rules, found, i = Controller(bugs), [r() for r in RULES], {}, 0
    states = set()
    end = (seq[-1][0] if seq else 0) + 11_000
    for now in range(0, end, TICK):
        events = []
        while i < len(seq) and seq[i][0] <= now:
            events.append(seq[i][1])
            c.handle(seq[i][1], now)
            i += 1
        c.step(now)
        if collect_coverage:
            states.add(_state_key(c, now))
        for rule in rules:
            if rule.check(now, events, c) and rule.name not in found:
                found[rule.name] = now
    return found, states


def run(sequence, bugs=()):
    return _simulate(sequence, bugs)[0]


def run_with_coverage(sequence, bugs=()):
    found, states = _simulate(sequence, bugs, collect_coverage=True)
    coverage = {"states": sorted(states), "covered": len(states),
                "universe": STATE_UNIVERSE_SIZE}
    return found, coverage
