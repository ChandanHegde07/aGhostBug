from .controller import Controller
from .oracles import RULES

TICK = 10


def run(sequence, bugs=()):
    """sequence: list of (time_ms, event). Returns {rule_name: first_violation_ms}."""
    seq = sorted(sequence, key=lambda e: e[0])
    c, rules, found, i = Controller(bugs), [r() for r in RULES], {}, 0
    end = (seq[-1][0] if seq else 0) + 11_000
    for now in range(0, end, TICK):
        events = []
        while i < len(seq) and seq[i][0] <= now:
            events.append(seq[i][1])
            c.handle(seq[i][1], now)
            i += 1
        c.step(now)
        for rule in rules:
            if rule.check(now, events, c) and rule.name not in found:
                found[rule.name] = now
    return found
