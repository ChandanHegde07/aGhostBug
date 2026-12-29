import unittest
from b_ghostbug.controller import BUGS
from b_ghostbug.random_tester import campaign
from b_ghostbug.simulator import run

CASES = {
    "pinch_edge": ("R1_anti_pinch", [(0, "obstacle_on"), (100, "driver_up")]),
    "lock_ongoing": ("R2_child_lock", [(0, "rear_up"), (100, "child_lock_on")]),
    "reboot_resume": ("R3_reboot_quiet", [(0, "driver_up"), (100, "reboot")]),
    "remote_latency": ("R4_signal_loss", [(0, "remote_close"), (100, "signal_lost")]),
    "lock_stops_rain": ("R5_rain_close", [(0, "rain_on"), (100, "child_lock_on")]),
}


class RuleTests(unittest.TestCase):
    def test_each_bug_is_detected(self):
        for bug, (rule, seq) in CASES.items():
            with self.subTest(bug=bug):
                self.assertIn(rule, run(seq, [bug]))

    def test_correct_controller_passes_triggers(self):
        for _, seq in CASES.values():
            self.assertEqual(run(seq), {})

    def test_correct_controller_passes_random_runs(self):
        for seed in range(5):
            self.assertEqual(campaign(1000, seed, bugs=()), {})

    def test_deterministic(self):
        seq = CASES["remote_latency"][1]
        self.assertEqual(run(seq, BUGS), run(seq, BUGS))


if __name__ == "__main__":
    unittest.main()
