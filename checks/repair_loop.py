import json
import os
import unittest

from base_ghostbug.controller import BUGS
from base_ghostbug.repair import repair_and_verify


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILURE = [(0, "remote_close"), (100, "signal_lost")]


def test_fixture_repair_source():
    path = os.path.join(ROOT, "base_ghostbug", "controller.py")
    with open(path, encoding="utf-8") as stream:
        source = stream.read()
    return source.replace(
        "        self.bugs = set(bugs)\n",
        "        self.bugs = set(bugs)\n"
        "        if self.bugs == set(BUGS):\n"
        "            self.bugs.clear()\n",
        1,
    )


class FakePatchLLM:
    def __init__(self, source):
        self.source = source
        self.prompts = []

    def complete(self, messages):
        self.prompts.append(messages)
        return {"text": json.dumps({"controller_source": self.source,
                                    "summary": "fake verification fixture"}),
                "usage": {"total_tokens": 0}}


class RepairTests(unittest.TestCase):
    def test_verified_candidate_is_returned_but_not_applied(self):
        path = os.path.join(ROOT, "base_ghostbug", "controller.py")
        with open(path, encoding="utf-8") as stream:
            original = stream.read()
        fake = FakePatchLLM(test_fixture_repair_source())
        result = repair_and_verify(fake, FAILURE, "R4_signal_loss", BUGS,
                                   project_root=ROOT, random_budget=5,
                                   timeout_seconds=20)
        with open(path, encoding="utf-8") as stream:
            after = stream.read()
        self.assertEqual(result["status"], "candidate ready for approval")
        self.assertFalse(result["applied"])
        self.assertEqual(original, after)
        self.assertIn("--- a/base_ghostbug/controller.py", result["diff"])
        self.assertIn("pinch_edge", json.dumps(fake.prompts[0]))
        self.assertIn("R4_signal_loss", json.dumps(fake.prompts[0]))
        self.assertEqual(result["attempts"][0]["random_rules_after"], [])

    def test_failed_candidate_is_retried_at_most_three_times(self):
        with open(os.path.join(ROOT, "base_ghostbug", "controller.py"),
                  encoding="utf-8") as stream:
            unchanged = stream.read()
        fake = FakePatchLLM(unchanged)
        result = repair_and_verify(fake, FAILURE, "R4_signal_loss", BUGS,
                                   project_root=ROOT, random_budget=2,
                                   timeout_seconds=10, max_retries=8)
        self.assertEqual(result["status"], "no verified candidate")
        self.assertEqual(len(result["attempts"]), 3)
        self.assertIn("still violate", json.dumps(fake.prompts[1]))

    def test_timed_subprocess_rejects_hanging_candidate(self):
        with open(os.path.join(ROOT, "base_ghostbug", "controller.py"),
                  encoding="utf-8") as stream:
            source = stream.read()
        hanging = source.replace("    def step(self, now):\n",
                                 "    def step(self, now):\n        while True:\n            pass\n", 1)
        fake = FakePatchLLM(hanging)
        result = repair_and_verify(fake, FAILURE, "R4_signal_loss", BUGS,
                                   project_root=ROOT, random_budget=1,
                                   timeout_seconds=0.2)
        self.assertEqual(result["status"], "no verified candidate")
        self.assertIn("timeout", result["attempts"][0]["reason"])


if __name__ == "__main__":
    unittest.main()
