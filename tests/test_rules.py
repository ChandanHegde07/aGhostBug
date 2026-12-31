import unittest
from base_ghostbug.controller import BUGS
from base_ghostbug.random_tester import campaign
from base_ghostbug.minimizer import minimize
from base_ghostbug.simulator import run

CASES = {
    "pinch_edge": ("R1_anti_pinch", [(0, "obstacle_on"), (100, "driver_up")]),
    "lock_ongoing": ("R2_child_lock", [(0, "rear_up"), (100, "child_lock_on")]),
    "reboot_resume": ("R3_reboot_quiet", [(0, "driver_up"), (100, "reboot")]),
    "remote_latency": ("R4_signal_loss", [(0, "remote_close"), (100, "signal_lost")]),
    "lock_stops_rain": ("R5_rain_close", [(0, "rain_on"), (100, "child_lock_on")]),
}
HARD_CASES = {
    "pinch_rearm_race": ("R1_anti_pinch", [(0, "driver_up"), (10, "obstacle_on"),
        (20, "obstacle_off"), (30, "driver_up"), (40, "obstacle_on")]),
    "reboot_pending_race": ("R3_reboot_quiet", [(0, "remote_close"),
        (10, "signal_lost"), (20, "reboot")]),
    "rain_unlock_race": ("R5_rain_close", [(0, "rain_on"),
        (10, "child_lock_on"), (20, "child_lock_off")]),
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

    def test_minimizer_preserves_failure_and_removes_irrelevant_event(self):
        seq = [(20, "driver_up"), (100, "remote_close"),
               (200, "signal_lost"), (500, "park")]
        result = minimize(seq, "R4_signal_loss", ["remote_latency"])
        self.assertEqual(result["sequence"], [(0, "remote_close"), (0, "signal_lost")])
        self.assertIn("R4_signal_loss", run(result["sequence"], ["remote_latency"]))
        self.assertEqual(result["original_length"], 4)
        self.assertEqual(result["final_length"], 2)

    def test_harder_bugs_trigger_and_correct_controller_passes(self):
        for bug, (rule, seq) in HARD_CASES.items():
            with self.subTest(bug=bug):
                self.assertIn(rule, run(seq, [bug]))
                self.assertEqual(run(seq, []), {})


if __name__ == "__main__":
    unittest.main()
