"""python main.py                      run the random baseline
   python main.py --replay results/failures.json"""
import argparse, csv, json, os, statistics
from b_ghostbug.controller import BUGS
from b_ghostbug.oracles import RULES
from b_ghostbug.random_tester import campaign
from b_ghostbug.simulator import run


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--budget", type=int, default=1000, help="simulation runs per trial")
    p.add_argument("--trials", type=int, default=10)
    p.add_argument("--max-len", type=int, default=12)
    p.add_argument("--replay")
    a = p.parse_args()

    if a.replay:
        with open(a.replay) as f:
            for rule, item in json.load(f).items():
                print(rule, "reproduced" if rule in run(item["sequence"], BUGS) else "NOT reproduced")
        return

    os.makedirs("results", exist_ok=True)
    trials = [campaign(a.budget, seed, BUGS, a.max_len) for seed in range(a.trials)]
    print(f"Random testing: {a.trials} trials x {a.budget} runs\n")
    print(f"{'rule':<18}{'found in':>10}{'median first run':>18}{'median length':>15}")
    with open("results/baseline.csv", "w", newline="") as f:
        out = csv.writer(f)
        out.writerow(["seed", "rule", "first_run", "length"])
        for seed, t in enumerate(trials):
            for rule, item in t.items():
                out.writerow([seed, rule, item["run"], len(item["sequence"])])
    examples = {}
    for r in RULES:
        hits = [t[r.name] for t in trials if r.name in t]
        first = statistics.median(h["run"] for h in hits) if hits else "-"
        length = statistics.median(len(h["sequence"]) for h in hits) if hits else "-"
        print(f"{r.name:<18}{f'{len(hits)}/{a.trials}':>10}{first:>18}{length:>15}")
        if hits:
            examples[r.name] = min(hits, key=lambda h: len(h["sequence"]))
    with open("results/failures.json", "w") as f:
        json.dump(examples, f, indent=2)
    print("\nMedians cover only trials that found the rule. Saved to results/")


if __name__ == "__main__":
    main()
