"""Delta-debugging and timing minimization for failing event sequences."""

from .simulator import run


def minimize(sequence, rule, bugs):
    """Return a minimized failure and accounting information.

    Events retain their original order. Gap shrinking can bring events to the
    same virtual timestamp, which the simulator supports.
    """
    original = [(int(t), ev) for t, ev in sequence]
    current = list(original)
    runs = 0

    def fails(candidate):
        nonlocal runs
        runs += 1
        return rule in run(candidate, bugs)

    if not fails(current):
        raise ValueError("sequence does not fail the requested rule")

    changed = True
    while changed:
        changed = False

        # Classic ddmin: remove chunks, then progressively smaller chunks.
        n = 2
        while len(current) >= 2:
            size = (len(current) + n - 1) // n
            reduced = False
            for start in range(0, len(current), size):
                candidate = current[:start] + current[start + size:]
                if candidate and fails(candidate):
                    current = candidate
                    changed = reduced = True
                    n = max(n - 1, 2)
                    break
            if reduced:
                continue
            if n >= len(current):
                break
            n = min(len(current), n * 2)

        if current and current[0][0] > 0:
            offset = current[0][0]
            candidate = [(t - offset, ev) for t, ev in current]
            if fails(candidate):
                current = candidate
                changed = True

        # Reduce each adjacent gap in descending chunk sizes. Repeating the
        # outer loop handles interactions between individually necessary gaps.
        for index in range(1, len(current)):
            gap = current[index][0] - current[index - 1][0]
            chunk = gap
            while chunk > 0:
                candidate = list(current)
                for j in range(index, len(candidate)):
                    candidate[j] = (candidate[j][0] - chunk, candidate[j][1])
                if fails(candidate):
                    current = candidate
                    changed = True
                    gap -= chunk
                    chunk = gap
                else:
                    chunk //= 2

    start = current[0][0] if current else 0
    end = current[-1][0] if current else 0
    return {
        "sequence": current,
        "original_length": len(original),
        "final_length": len(current),
        "final_duration_ms": end - start,
        "simulation_runs": runs,
    }
