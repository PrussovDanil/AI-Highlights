import unittest

from app.expectation_stages import CLASSES, Example, analyze


class StagesTest(unittest.TestCase):
    def setUp(self):
        self.payload = dict(lines=[dict(id=1, at=-1, channel="discord", text="Опоздали")],
                            hud=[], comment="private")
        self.examples = [Example("other", "phrase", label, "explanation") for label in CLASSES]
        self.answers = [
            dict(observation="round ended", ref="L1"),
            dict(expected="win", intent_ref="L1", outcome="loss", result_ref="L1", surprise="yes"),
            dict(cause="game", ref="L1"),
        ]
        self.calls = []

    def chat(self, prompt, body, schema):
        self.assertNotIn("private", str(body))
        self.calls.append(body)
        answer = self.answers[len(self.calls)-1]
        self.assertEqual(set(schema["required"]), set(answer))
        return answer

    def classify(self):
        return analyze(self.chat, "target", self.payload, [], self.examples)

    def test_examples_only_in_last_stage(self):
        result = self.classify()
        first, second, third = self.calls
        self.assertEqual(set(first), {"target"})
        self.assertEqual(set(second), {"target", "fact"})
        self.assertEqual(second["fact"], result["fact"])
        self.assertEqual(third["turn"], result["turn"])
        self.assertEqual(len(third["examples"]), 3)
        self.assertEqual(result["cause"], "game")
        self.assertEqual(result["surprise"], "yes")
        self.assertFalse(result["cause_confirmed"])

    def test_unreferenced_outputs(self):
        self.answers[0]["ref"] = self.answers[1]["result_ref"] = self.answers[2]["ref"] = "0"
        result = self.classify()
        self.assertIsNone(self.calls[1]["fact"])
        self.assertIsNone(self.calls[2]["turn"])
        self.assertEqual(result["cause"], "unknown")
        self.assertEqual(result["surprise"], "unknown")

    def test_placeholder_outcomes(self):
        for value in ("game", "L1", "?", "Win."):
            self.calls.clear()
            self.answers[1]["outcome"] = value
            self.assertEqual(self.classify()["surprise"], "unknown")
            self.assertIsNone(self.calls[2]["turn"])

    def test_bad_reference(self):
        self.answers[0]["ref"] = "V1"
        with self.assertRaises(ValueError):
            self.classify()
        self.assertEqual(len(self.calls), 1)

    def test_shared_recording(self):
        self.examples[0] = Example("target", "phrase", CLASSES[0], "note")
        with self.assertRaises(ValueError):
            self.classify()
        self.assertFalse(self.calls)
