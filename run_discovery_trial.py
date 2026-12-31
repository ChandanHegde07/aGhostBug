import argparse
import json
import os
import time

from base_ghostbug.agent import GroqClient, run_agent, run_random_with_coverage
from base_ghostbug.controller import BUGS


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget", type=int, default=5)
    parser.add_argument("--max-len", type=int, default=8)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--model", default=None)
    parser.add_argument("--output-prefix", default="results/small-trial")
    args = parser.parse_args()
    if args.budget < 1 or args.max_len < 2:
        parser.error("budget must be positive and max-len must be at least 2")

    try:
        client = GroqClient(model=args.model)
    except RuntimeError as exc:
        parser.exit(2, f"error: {exc}\n")
    if os.path.exists(args.output_prefix + "-summary.json"):
        args.output_prefix += "-" + str(int(time.time()))
    agent_path = args.output_prefix + "-agent.jsonl"
    random_path = args.output_prefix + "-random.jsonl"

    started = time.perf_counter()
    agent = run_agent(client, args.budget, args.max_len, BUGS, agent_path)
    agent["wall_seconds"] = time.perf_counter() - started
    started = time.perf_counter()
    random_result = run_random_with_coverage(args.budget, args.seed, BUGS,
                                             args.max_len, random_path)
    random_result["wall_seconds"] = time.perf_counter() - started
    summary = {"settings": {"model": client.model, "simulation_budget_each": args.budget,
                            "max_sequence_length_each": args.max_len, "random_seed": args.seed},
               "agent": agent, "random": random_result,
               "logs": {"agent": agent_path, "random": random_path}}
    summary_path = args.output_prefix + "-summary.json"
    os.makedirs(os.path.dirname(summary_path) or ".", exist_ok=True)
    with open(summary_path, "w", encoding="utf-8") as stream:
        json.dump(summary, stream, indent=2)
    print(json.dumps({"settings": summary["settings"],
                      "agent": {k: v for k, v in agent.items() if k != "coverage"},
                      "agent_coverage": agent["coverage"]["covered"],
                      "random_findings": random_result["findings"],
                      "random_coverage": random_result["coverage"]["covered"],
                      "summary": summary_path}, indent=2))


if __name__ == "__main__":
    main()
