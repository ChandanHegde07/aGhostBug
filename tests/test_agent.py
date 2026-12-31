import json
import io
import os
import tempfile
import unittest
import urllib.error
from unittest import mock

from base_ghostbug.agent import GroqClient, initial_prompt, run_agent, validate_sequence
from base_ghostbug.simulator import STATE_UNIVERSE_SIZE, run_with_coverage


class FakeLLM:
    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts = []

    def complete(self, messages):
        self.prompts.append(messages)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return {"text": response, "usage": {"total_tokens": 17}}


class AgentTests(unittest.TestCase):
    def test_validation_rejects_unknown_events_and_bad_times(self):
        for proposal in (
                {"sequence": [{"time_ms": 0, "event": "driver_up"},
                              {"time_ms": 10, "event": "secret_event"}]},
                {"sequence": [{"time_ms": 1, "event": "driver_up"},
                              {"time_ms": 10, "event": "driver_stop"}]},
                {"sequence": [{"time_ms": 20, "event": "driver_up"},
                              {"time_ms": 10, "event": "driver_stop"}]},
        ):
            with self.subTest(proposal=proposal), self.assertRaises(ValueError):
                validate_sequence(proposal, 4)

    def test_fake_loop_recovers_from_invalid_json_and_logs_each_round(self):
        fake = FakeLLM([
            '{"sequence":[{"time_ms":0,"event":"not_an_event"},{"time_ms":10,"event":"driver_up"}]}',
            '{"sequence":[{"time_ms":0,"event":"driver_up"},{"time_ms":10,"event":"obstacle_on"}]}',
        ])
        with tempfile.TemporaryDirectory() as tmp:
            log_path = os.path.join(tmp, "agent.jsonl")
            result = run_agent(fake, 1, max_len=4, bugs=(), log_path=log_path)
            with open(log_path, encoding="utf-8") as stream:
                entries = [json.loads(line) for line in stream]
        self.assertEqual(result["simulation_runs"], 1)
        self.assertEqual(result["model_calls"], 2)
        self.assertEqual(result["tokens"], 34)
        self.assertIsNone(entries[0]["sequence"])
        self.assertIsNotNone(entries[1]["sequence"])
        self.assertEqual(fake.prompts[0][0]["role"], "system")
        self.assertIn("unknown event name", json.dumps(fake.prompts[1]))
        self.assertNotIn("pinch_edge", json.dumps(fake.prompts))
        self.assertNotIn("reboot_pending_race", json.dumps(fake.prompts))

    def test_api_error_stops_cleanly(self):
        fake = FakeLLM([RuntimeError("offline")])
        result = run_agent(fake, 3, max_len=4)
        self.assertEqual(result["simulation_runs"], 0)
        self.assertIn("offline", result["stop_reason"])

    def test_groq_client_retries_rate_limit(self):
        body = json.dumps({"choices": [{"message": {"content": "{}"}}],
                           "usage": {"total_tokens": 2}}).encode()
        rate_limit = urllib.error.HTTPError("url", 429, "slow down", {"Retry-After": "0"},
                                            io.BytesIO(b"rate limited"))
        sleeps = []
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "fake-key"}), \
                mock.patch("base_ghostbug.agent.urllib.request.urlopen",
                           side_effect=[rate_limit, io.BytesIO(body)]):
            client = GroqClient(retries=1, sleep=sleeps.append)
            answer = client.complete([{"role": "user", "content": "prompt"}])
        self.assertEqual(answer["attempts"], 2)
        self.assertEqual(answer["usage"]["total_tokens"], 2)
        self.assertEqual(sleeps, [0.0])

    def test_coverage_uses_abstract_state_combinations(self):
        _, coverage = run_with_coverage([(0, "driver_up"), (10, "child_lock_on")])
        self.assertEqual(coverage["universe"], STATE_UNIVERSE_SIZE)
        self.assertGreater(coverage["covered"], 0)
        prompt = json.dumps(initial_prompt(5, 4))
        self.assertIn(str(STATE_UNIVERSE_SIZE), prompt)


if __name__ == "__main__":
    unittest.main()
