import unittest

from app.staged_dialogue import analyze


class StagedDialogueTest(unittest.TestCase):
    def setUp(self):
        self.payload = dict(lines=[dict(id=1, channel="discord", at=-1, text="Опять!",
                                        note="hidden")], hud=[], author="hidden")
        self.cues = [dict(start=-3, end=0, signal="turn", rating="hidden")]
        self.votes = [dict(label="action", ref="V1", reason="Поворот"),
                      dict(label="situation", ref="L1", reason="Повтор"),
                      dict(label="game", ref="V1", line="1", reason="Манёвр")]

    def test_blind_sequence(self):
        calls = []

        def chat(prompt, body, schema):
            self.assertNotIn("hidden", str(body))
            self.assertEqual(set(body["sources"]), {"L1", "V1"})
            self.assertEqual(list(body["hypotheses"].values()), self.votes[:len(calls)])
            self.assertEqual("line" in schema["required"], len(calls) == 2)
            calls.append(body)
            return self.votes[len(calls)-1]

        result = analyze(chat, self.payload, self.cues)
        self.assertEqual(len(calls), 3)
        self.assertFalse(calls[0]["hypotheses"])
        self.assertEqual(result["cause"], "game")
        self.assertFalse(result["cause_confirmed"])

    def test_no_line_preserves_raw_vote(self):
        self.votes[-1]["line"] = "0"
        result = analyze(lambda *args: self.votes.pop(0), self.payload, self.cues)
        self.assertEqual(result["cause"], "unknown")
        self.assertEqual(result["stages"]["cause"]["label"], "game")

    def test_bad_evidence_stops_chain(self):
        self.votes[1]["ref"] = "H99"
        with self.assertRaises(ValueError):
            analyze(lambda *args: self.votes.pop(0), self.payload, self.cues)
        self.assertEqual(len(self.votes), 1)

    def test_reject_unavailable_line(self):
        self.votes[-1]["line"] = "2"
        with self.assertRaises(ValueError):
            analyze(lambda *args: self.votes.pop(0), self.payload, self.cues)
