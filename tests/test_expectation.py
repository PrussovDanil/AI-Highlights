import unittest

from app.expectation import Example, assess, select_examples


class ExpectationTest(unittest.TestCase):
    target = dict(lines=[dict(id=1, at=-1, channel="discord", text="Да ну!")],
                  hud=[], comment="hidden", cause="hidden")
    demos = [Example("other", "line", cause, "note") for cause in ("both", "game", "speech")]

    def reply(self, **updates):
        def chat(prompt, body, schema):
            self.assertNotIn("hidden", str(body))
            self.assertEqual(set(body["target"]), {"L1"})
            self.assertIn("L1", schema["properties"]["ref"]["enum"])
            return dict(dict(expected="win", outcome="loss", reason="reversal",
                             ref="L1", surprise="yes", cause="game"), **updates)
        return chat

    def test_blind(self):
        for examples in ([], self.demos):
            result = assess(self.reply(), "test", self.target, [], examples)
            self.assertEqual((result["cause"], result["surprise"]), ("game", "yes"))
            self.assertFalse(result["cause_confirmed"])

    def test_rotation(self):
        pool = [Example("test", "secret", "game", "hidden"), *self.demos]
        examples = select_examples(pool, "test", 1)
        self.assertEqual([e.cause for e in examples], ["game", "both", "speech"])
        self.assertTrue(all(e.recording == "other" for e in examples))
        with self.assertRaises(ValueError):
            select_examples(pool, "other", 1)

    def test_exclusion(self):
        for examples in (self.demos, self.demos[:2], self.demos[:1] * 3):
            with self.assertRaises(ValueError):
                assess(self.reply(), "other ", self.target, [], examples)

    def test_abstain(self):
        for args in (dict(ref="0"), dict(expected="?"), dict(outcome="?"), dict(outcome="unknown"),
                     dict(expected="game"), dict(outcome="L1"), dict(outcome="Win.")):
            result = assess(self.reply(**args), "test", self.target, [])
            self.assertEqual(result["surprise"], "unknown")
            if "ref" in args:
                self.assertEqual(result["cause"], "unknown")

    def test_invalid(self):
        for args in (dict(ref="H1"), dict(cause="x"), dict(expected=None), dict(extra="x")):
            with self.assertRaises(ValueError):
                assess(self.reply(**args), "test", self.target, [])
