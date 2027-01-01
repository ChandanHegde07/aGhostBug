"""Propose and verify a controller-only repair; this command never applies it."""

import argparse
import json

from base_ghostbug.agent import GroqClient, RULE_TEXT
from base_ghostbug.controller import BUGS
from base_ghostbug.repair import repair_and_verify


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--failures", required=True,
                        help="JSON failure map produced by the discovery/random runner")
    parser.add_argument("--rule", required=True, choices=tuple(RULE_TEXT))
    parser.add_argument("--model", default=None)
    parser.add_argument("--bugs", default=",".join(BUGS),
                        help="harness-only enabled bug flags; not sent as a separate prompt field")
    parser.add_argument("--random-budget", type=int, default=100)
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--log", default="results/repair_attempts.jsonl")
    args = parser.parse_args()
    enabled = [name for name in args.bugs.split(",") if name]
    unknown = sorted(set(enabled) - set(BUGS))
    if unknown:
        parser.error("unknown harness bug flags")
    try:
        with open(args.failures, encoding="utf-8") as stream:
            failures = json.load(stream)
        item = failures[args.rule]
        sequence = item["sequence"]
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        parser.error(f"could not read sequence for requested rule: {exc}")
    try:
        client = GroqClient(model=args.model)
    except RuntimeError as exc:
        parser.exit(2, f"error: {exc}\n")
    result = repair_and_verify(client, sequence, args.rule, enabled,
                               random_budget=args.random_budget,
                               timeout_seconds=args.timeout, log_path=args.log)
    print(f"Status: {result['status']}")
    print(f"Applied to working controller: {result['applied']}")
    print(f"Attempts: {len(result['attempts'])}")
    print("Diff (review before applying):")
    print(result["diff"] or "(no candidate diff)")
    print(f"Attempt log: {args.log}")


if __name__ == "__main__":
    main()
