"""Controller-only repair proposals verified in temporary, timed subprocesses."""

import difflib
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time

from .agent import RULE_TEXT, _write_log
from .minimizer import minimize
from .random_tester import random_sequence
from .simulator import TICK, run


REPAIR_SYSTEM = """You are proposing a repair to the supplied Python vehicle controller.
You may edit only the controller source included in the user message. Do not change safety rules, tests, the simulator, event names, or test expectations. Preserve the public Controller interface.
Return one JSON object with exactly these keys: controller_source (the complete replacement Python source for controller.py) and summary (a short explanation). Do not include markdown outside the JSON object."""


def _candidate_prompt(controller_source, rule, sequence, feedback=None):
    user = (f"Violated safety rule: {rule}\n{RULE_TEXT[rule]}\n\n"
            "Minimized failing sequence as JSON [time_ms, event] pairs:\n"
            f"{json.dumps(sequence)}\n\n"
            "Current controller.py source (bug names and explanatory comments are included):\n"
            "```python\n" + controller_source + "\n```\n\n"
            "Return the full repaired controller source. The verifier will run the original sequence, "
            "nearby timing variants, the unchanged test suite, and paired deterministic random tests.")
    if feedback:
        user += "\n\nThe previous candidate was rejected. Fix this verification reason:\n" + feedback
    return [{"role": "system", "content": REPAIR_SYSTEM}, {"role": "user", "content": user}]


def _parse_response(response):
    raw = response if isinstance(response, str) else response.get("text")
    value = json.loads(raw)
    if not isinstance(value, dict) or set(value) != {"controller_source", "summary"}:
        raise ValueError("response must contain controller_source and summary only")
    source = value["controller_source"]
    if not isinstance(source, str) or not source.strip():
        raise ValueError("controller_source must be nonempty text")
    if not isinstance(value["summary"], str):
        raise ValueError("summary must be text")
    compile(source, "candidate_controller.py", "exec")
    return source, value["summary"], raw


def _timing_variations(sequence, tick=TICK):
    """Return the base plus one-event +/- one-tick perturbations that keep order."""
    variants = {tuple(sequence)}
    for index, (stamp, event) in enumerate(sequence):
        for delta in (-tick, tick):
            changed = list(sequence)
            new_stamp = stamp + delta
            if new_stamp < 0:
                continue
            if index and new_stamp < changed[index - 1][0]:
                continue
            if index + 1 < len(changed) and new_stamp > changed[index + 1][0]:
                continue
            changed[index] = (new_stamp, event)
            variants.add(tuple(changed))
    return [list(item) for item in sorted(variants)]


def _copy_project(project_root, destination):
    for name in ("base_ghostbug", "tests"):
        shutil.copytree(os.path.join(project_root, name), os.path.join(destination, name),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def _candidate_process(workspace, bugs, cases, random_sequences, timeout):
    payload = json.dumps({"bugs": list(bugs), "cases": cases,
                          "random_sequences": random_sequences})
    script = r'''
import json, sys
from base_ghostbug.simulator import run
p=json.loads(sys.argv[1])
case_results=[]
for seq in p["cases"]:
    case_results.append(run([(int(t), ev) for t, ev in seq], p["bugs"]))
random_rules=set()
for seq in p["random_sequences"]:
    random_rules.update(run([(int(t), ev) for t, ev in seq], p["bugs"]))
print(json.dumps({"case_results": case_results, "random_rules": sorted(random_rules)}))
'''
    env = {"PATH": os.environ.get("PATH", ""), "PYTHONIOENCODING": "utf-8"}
    completed = subprocess.run([sys.executable, "-c", script, payload], cwd=workspace,
                               env=env, capture_output=True, text=True, timeout=timeout)
    if completed.returncode:
        raise RuntimeError(f"candidate simulation subprocess exited {completed.returncode}: "
                           f"{completed.stderr[-3000:]}")
    return json.loads(completed.stdout)


def _run_tests(workspace, timeout):
    env = {"PATH": os.environ.get("PATH", ""), "PYTHONIOENCODING": "utf-8"}
    completed = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                               cwd=workspace, env=env, capture_output=True, text=True,
                               timeout=timeout)
    output = (completed.stdout + completed.stderr)[-5000:]
    if completed.returncode:
        raise RuntimeError(f"unchanged test suite failed (exit {completed.returncode}):\n{output}")
    return output


def _unified_diff(original, candidate):
    return "".join(difflib.unified_diff(original.splitlines(True), candidate.splitlines(True),
                                        fromfile="a/base_ghostbug/controller.py",
                                        tofile="b/base_ghostbug/controller.py"))


def repair_and_verify(client, sequence, rule, bugs, project_root=None, max_len=12,
                      random_budget=100, random_seed=9173, timeout_seconds=30,
                      max_retries=3, log_path=None):
    """Propose, stage, and verify controller repairs; never writes to the working tree.

    A returned accepted candidate is only a diff and source string. The caller must
    obtain explicit approval before applying either to the real controller.
    """
    if project_root is None:
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    max_retries = min(3, max(1, int(max_retries)))
    controller_path = os.path.join(project_root, "base_ghostbug", "controller.py")
    with open(controller_path, encoding="utf-8") as stream:
        original_source = stream.read()

    minimized = minimize(sequence, rule, bugs)
    short_sequence = minimized["sequence"]
    cases = [sequence, short_sequence] + _timing_variations(short_sequence)
    cases = [list(item) for item in dict.fromkeys(tuple(tuple(ev) for ev in case) for case in cases)]

    rng = random.Random(random_seed)
    random_sequences = [random_sequence(rng, max_len) for _ in range(random_budget)]
    baseline_random_rules = set()
    for candidate_sequence in random_sequences:
        baseline_random_rules.update(run(candidate_sequence, bugs))

    feedback = None
    attempts = []
    for attempt_number in range(1, max_retries + 1):
        messages = _candidate_prompt(original_source, rule, short_sequence, feedback)
        response = None
        try:
            response = client.complete(messages)
            candidate_source, summary, raw = _parse_response(response)
            diff = _unified_diff(original_source, candidate_source)
        except Exception as exc:
            reason = f"invalid patch response: {exc}"
            attempts.append({"attempt": attempt_number, "accepted": False, "reason": reason,
                             "diff": ""})
            _write_log(log_path, {"attempt": attempt_number, "prompt": messages,
                                  "response": response if "response" in locals() else None,
                                  "minimized_sequence": short_sequence, "result": None,
                                  "reason": reason})
            feedback = reason
            continue

        reason = None
        scenario_result = None
        test_output = ""
        random_rules_after = set()
        try:
            with tempfile.TemporaryDirectory(prefix="ghostbug-repair-") as workspace:
                _copy_project(project_root, workspace)
                candidate_path = os.path.join(workspace, "base_ghostbug", "controller.py")
                with open(candidate_path, "w", encoding="utf-8") as stream:
                    stream.write(candidate_source)
                scenario_result = _candidate_process(workspace, bugs, cases,
                                                     random_sequences, timeout_seconds)
                failing_cases = [index for index, result in enumerate(
                    scenario_result["case_results"]) if result]
                random_rules_after = set(scenario_result["random_rules"])
                new_random_rules = sorted(random_rules_after - baseline_random_rules)
                if failing_cases:
                    reason = f"original or timing-variation cases still violate rules: {failing_cases}"
                else:
                    test_output = _run_tests(workspace, timeout_seconds)
                    if new_random_rules:
                        reason = f"random testing introduced rule violations: {new_random_rules}"
        except subprocess.TimeoutExpired:
            reason = f"candidate subprocess exceeded {timeout_seconds}s timeout"
        except Exception as exc:
            reason = str(exc)

        accepted = reason is None
        attempt = {"attempt": attempt_number, "accepted": accepted,
                   "reason": reason or "all verification gates passed", "summary": summary,
                   "diff": diff, "random_rules_before": sorted(baseline_random_rules),
                   "random_rules_after": sorted(random_rules_after),
                   "test_output": test_output}
        attempts.append(attempt)
        _write_log(log_path, {"attempt": attempt_number, "prompt": messages, "response": raw,
                              "minimized_sequence": short_sequence, "sequence_variations": cases,
                              "result": {"accepted": accepted, "reason": attempt["reason"],
                                         "random_rules_before": sorted(baseline_random_rules),
                                         "random_rules_after": sorted(random_rules_after)},
                              "diff": diff})
        if accepted:
            return {"status": "candidate ready for approval", "rule": rule,
                    "minimization": minimized, "attempts": attempts,
                    "diff": diff, "candidate_source": candidate_source,
                    "applied": False}
        feedback = reason

    return {"status": "no verified candidate", "rule": rule,
            "minimization": minimized, "attempts": attempts,
            "diff": attempts[-1].get("diff", "") if attempts else "", "applied": False}
