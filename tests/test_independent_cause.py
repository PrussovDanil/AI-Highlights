import unittest

from app.independent_cause import QUESTIONS, analyze, classify


class IndependentCauseTests(unittest.TestCase):
    def test_positive_evidence(self):
        for votes, expected in [
            ((), "unknown"), (("speech",), "speech"), (("game",), "game"),
            (("adds",), "both"), (("game", "speech"), "both"),
        ]:
            with self.subTest(votes=votes):
                answers = {k: dict(answer="yes" if k in votes else "no",
                                   confidence="high", ref="L1") for k in QUESTIONS}
                self.assertEqual(classify(answers), (expected, bool(votes)))

    def test_missing_support_and_low_confidence(self):
        answers = {k: dict(answer="yes", confidence="low", ref="0") for k in QUESTIONS}
        self.assertEqual(classify(answers), ("unknown", False))
        answers["speech"]["ref"] = "L1"
        self.assertEqual(classify(answers), ("speech", False))

    def test_isolated_requests(self):
        calls = []

        def chat(prompt, body, schema):
            calls.append(prompt)
            self.assertEqual(body, {"target": {"L1": dict(at=0, channel="discord", text="ой")}})
            if "goal" in schema["properties"]:
                return dict(goal="?", outcome="?", goal_ref="0", outcome_ref="0")
            return dict(reason="?", ref="0", answer="unknown", confidence="low")

        line = dict(id=1, at=0, channel="discord", text="ой", comment="hidden")
        result = analyze(chat, dict(lines=[line], hud=[], cause="game"), [])
        self.assertEqual(len(set(calls)), 4)
        self.assertEqual(result["cause"], "unknown")
        self.assertFalse(result["cause_confirmed"])

    def test_no_visual_reference_for_speech(self):
        def chat(*args):
            return dict(reason="шутка", ref="H1", answer="yes", confidence="high")

        hud = [dict(signal="flash", times=[0], repeated=False)]
        with self.assertRaisesRegex(ValueError, "Invalid stage output"):
            analyze(chat, dict(lines=[], hud=hud), [])
