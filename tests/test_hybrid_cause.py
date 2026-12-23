import unittest

from app.hybrid_cause import analyze, consensus


class HybridCauseTest(unittest.TestCase):
    def predict(self, direct="both", staged="game", **changes):
        payload = dict(hud=[], comment="hidden", lines=[
            dict(id=1, at=1, channel="microphone", text="Промазал, а хотел попасть")])

        def chat(prompt, body, schema):
            self.assertEqual(set(body), {"target"})
            self.assertNotIn("hidden", str(body))
            return dict(dict(goal="?", result="?", line="L1", event="L1", role="comment"), **changes)
        return analyze(chat, payload, [], direct, staged)

    def test_same_line_reversed(self):
        result = self.predict(goal="хотел попасть", result="промазал", event="0")
        self.assertEqual(result["refs"], dict(goal="L1", result="L1"))
        self.assertTrue(result["quoted_pair"])
        self.assertEqual(result["cause"], "game")
        self.assertFalse(result["cause_confirmed"])

    def test_fabricated_and_partial(self):
        for phrase in ("мазал", "забыл", "?", "хотел попасть"):
            self.assertFalse(self.predict(goal="хотел попасть", result=phrase)["quoted_pair"])

    def test_roles(self):
        for role, label in [("comment", "game"), ("adds", "both"), ("standalone", "speech"),
                            ("unclear", "both")]:
            self.assertEqual(self.predict(role=role)["cause"], label)

    def test_no_evidence(self):
        self.assertEqual(self.predict(line="0", event="0", role="adds")["cause"], "unknown")

    def test_invalid(self):
        for kwargs in (dict(line="L2"), dict(role="other"), dict(direct="other")):
            with self.assertRaises(ValueError):
                self.predict(**kwargs)

    def test_consensus(self):
        self.assertEqual(consensus("game", "game", "speech"), "game")
        self.assertEqual(consensus("both", "game", "speech"), "speech")
        self.assertEqual(consensus("unknown", "unknown", "game"), "unknown")
        with self.assertRaises(ValueError):
            consensus("game", "other", "speech")
