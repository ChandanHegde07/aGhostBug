"""Groq-backed event-sequence discovery with strict validation and JSONL logs."""

import json
import os
import time
import urllib.error
import urllib.request

from .random_tester import EVENTS, GAPS, random_sequence
from .simulator import STATE_UNIVERSE_SIZE, run_with_coverage


RULE_TEXT = {
    "R1_anti_pinch": "A front window must not keep closing on an obstacle for 100 ms.",
    "R2_child_lock": "Child lock must stop rear-switch movement.",
    "R3_reboot_quiet": "There must be no window movement after reboot without a new command.",
    "R4_signal_loss": "Remote movement must stop within 500 ms of signal loss.",
    "R5_rain_close": ("Rain must close a parked car's windows within 10 seconds, unless the user "
                       "intervenes, the car reboots, or an obstacle is present."),
}

SYSTEM_PROMPT = """You are GhostBug, an agent that searches for unsafe timing interactions in a simulated vehicle body controller.
Use only the event names, five safety rules, and run results supplied by the user. The controller implementation and planted bug identities are hidden. Do not guess or name hidden bugs.
Return exactly one JSON object with this shape: {\"sequence\":[{\"time_ms\":0,\"event\":\"driver_up\"},{\"time_ms\":10,\"event\":\"obstacle_on\"}]}
Use 2 to MAX_LEN events. Times must be nonnegative integers on the 10 ms grid, in nondecreasing order, and no greater than MAX_TIME ms. Event names must come from the supplied list. Include no markdown or explanation outside the JSON object."""


def load_local_env(path=None):
    """Load simple KEY=value lines from .env without overriding the shell environment."""
    if path is None:
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env")
    try:
        with open(path, encoding="utf-8") as stream:
            for raw in stream:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key, value = key.strip(), value.strip().strip("\"'")
                if key and key not in os.environ:
                    os.environ[key] = value
    except FileNotFoundError:
        pass


class GroqClient:
    """Minimal standard-library client for Groq's OpenAI-compatible chat API."""

    endpoint = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(self, model=None, retries=3, timeout=45, sleep=time.sleep):
        load_local_env()
        self.api_key = os.environ.get("GROQ_API_KEY", "").strip()
        if not self.api_key:
            raise RuntimeError("GROQ_API_KEY is missing; set it in the environment or .env")
        self.model = model or os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
        self.retries, self.timeout, self.sleep = retries, timeout, sleep

    def complete(self, messages):
        payload = json.dumps({"model": self.model, "messages": messages,
                              "temperature": 0.4, "response_format": {"type": "json_object"}}).encode()
        request = urllib.request.Request(self.endpoint, data=payload, method="POST", headers={
            "Authorization": "Bearer " + self.api_key,
            "Content-Type": "application/json",
        })
        last_error = None
        for attempt in range(self.retries + 1):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    body = json.loads(response.read().decode("utf-8"))
                return {"text": body["choices"][0]["message"]["content"],
                        "usage": body.get("usage", {}), "attempts": attempt + 1}
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:1000]
                last_error = RuntimeError(f"Groq HTTP {exc.code}: {detail}")
                retryable = exc.code == 429 or exc.code >= 500
                if not retryable:
                    raise last_error
                retry_after = exc.headers.get("Retry-After")
                delay = float(retry_after) if retry_after and retry_after.isdigit() else 2 ** attempt
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_error = RuntimeError(f"Groq network error: {exc}")
                delay = 2 ** attempt
            if attempt >= self.retries:
                break
            self.sleep(delay)
        raise RuntimeError(f"Groq request stopped after {self.retries + 1} attempts: {last_error}")


def validate_sequence(value, max_len=12):
    """Parse a response payload and return normalized (time_ms, event) tuples."""
    if not isinstance(value, dict) or set(value) != {"sequence"}:
        raise ValueError("response must be a JSON object with only a sequence field")
    seq = value["sequence"]
    if not isinstance(seq, list) or not 2 <= len(seq) <= max_len:
        raise ValueError(f"sequence must contain 2 to {max_len} events")
    max_time = max_len * max(GAPS)
    result = []
    previous = -1
    for index, item in enumerate(seq):
        if not isinstance(item, dict) or set(item) != {"time_ms", "event"}:
            raise ValueError(f"event {index} must contain only time_ms and event")
        stamp, event = item["time_ms"], item["event"]
        if type(stamp) is not int or stamp < 0 or stamp > max_time or stamp % 10:
            raise ValueError(f"event {index} time_ms must be a 10 ms grid integer from 0 to {max_time}")
        if stamp < previous:
            raise ValueError("event times must be nondecreasing")
        if event not in EVENTS:
            raise ValueError(f"event {index} has unknown event name")
        result.append((stamp, event))
        previous = stamp
    return result


def _messages(max_len, remaining, memory, previous_error=None):
    max_time = max_len * max(GAPS)
    system = SYSTEM_PROMPT.replace("MAX_LEN", str(max_len)).replace("MAX_TIME", str(max_time))
    rules = "\n".join(f"- {name}: {description}" for name, description in RULE_TEXT.items())
    memory_text = json.dumps(memory[-8:], separators=(",", ":"))
    user = (f"Events: {', '.join(EVENTS)}\n\nSafety rules:\n{rules}\n\n"
            f"Simulation settings: at most {remaining} simulation runs remain; maximum sequence length {max_len}; "
            f"times use 10 ms increments up to {max_time} ms. Abstract state coverage has {STATE_UNIVERSE_SIZE} "
            "possible combinations of front motion, rear motion, child lock, signal state, and boot state.\n\n"
            f"Recent memory: {memory_text}\n")
    if previous_error:
        user += f"\nYour previous response was rejected: {previous_error}. Return a corrected JSON object."
    user += "\nPropose one sequence likely to expose a rule violation or reach new controller states."
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def initial_prompt(budget, max_len=12):
    """Return the exact first-round messages, for review before a model call."""
    return _messages(max_len, budget, [])


def _write_log(path, item):
    if not path:
        return
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "a", encoding="utf-8") as stream:
        stream.write(json.dumps(item, separators=(",", ":")) + "\n")


def run_agent(client, budget, max_len=12, bugs=(), log_path=None):
    """Run one LLM search. Invalid proposals do not consume simulation runs."""
    findings, coverage, memory = {}, set(), []
    used, attempts, tokens = 0, 0, 0
    stop_reason = "simulation budget reached"
    proposal_limit = max(1, budget * 3)
    while used < budget and attempts < proposal_limit:
        messages = _messages(max_len, budget - used, memory)
        attempts += 1
        raw = None
        usage = {}
        try:
            response = client.complete(messages)
            if isinstance(response, str):
                raw = response
            else:
                raw, usage = response.get("text"), response.get("usage", {})
            tokens += usage.get("total_tokens", usage.get("prompt_tokens", 0) +
                                usage.get("completion_tokens", 0))
            try:
                proposal = json.loads(raw)
                sequence = validate_sequence(proposal, max_len)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                rejection = str(exc)
                memory.append({"attempt": attempts, "status": "rejected", "reason": rejection})
                _write_log(log_path, {"attempt": attempts, "prompt": messages, "response": raw,
                                      "sequence": None, "result": None, "error": rejection,
                                      "usage": usage})
                continue
            result, seen = run_with_coverage(sequence, bugs)
            prior_coverage = set(coverage)
            used += 1
            coverage.update(seen["states"])
            for rule, at_ms in result.items():
                findings.setdefault(rule, {"run": used, "at_ms": at_ms, "sequence": sequence})
            summary = {"attempt": attempts, "status": "violation" if result else "pass",
                       "sequence": sequence, "violations": result,
                       "new_states": sorted(set(seen["states"]) - prior_coverage)}
            summary["states"] = len(seen["states"])
            memory.append(summary)
            _write_log(log_path, {"attempt": attempts, "prompt": messages, "response": raw,
                                  "sequence": sequence, "result": result, "coverage": seen,
                                  "usage": usage})
        except Exception as exc:
            stop_reason = f"stopped after API error: {exc}"
            _write_log(log_path, {"attempt": attempts, "prompt": messages, "response": raw,
                                  "sequence": None, "result": None, "error": stop_reason,
                                  "usage": usage})
            break
    if used < budget and attempts >= proposal_limit and stop_reason == "simulation budget reached":
        stop_reason = "proposal limit reached before simulation budget"
    return {"findings": findings, "simulation_runs": used, "model_calls": attempts,
            "tokens": tokens, "coverage": {"states": sorted(coverage), "covered": len(coverage),
                                             "universe": STATE_UNIVERSE_SIZE},
            "stop_reason": stop_reason}


def run_random_with_coverage(budget, seed, bugs=(), max_len=12, log_path=None):
    """Measure the unchanged random proposal policy with the same state collector."""
    import random

    rng, findings, coverage = random.Random(seed), {}, set()
    for run_number in range(1, budget + 1):
        sequence = random_sequence(rng, max_len)
        result, seen = run_with_coverage(sequence, bugs)
        coverage.update(seen["states"])
        for rule, at_ms in result.items():
            findings.setdefault(rule, {"run": run_number, "at_ms": at_ms, "sequence": sequence})
        _write_log(log_path, {"run": run_number, "sequence": sequence, "result": result,
                              "coverage": seen})
    return {"findings": findings, "simulation_runs": budget,
            "coverage": {"states": sorted(coverage), "covered": len(coverage),
                         "universe": STATE_UNIVERSE_SIZE}}
