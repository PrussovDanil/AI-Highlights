import unittest

from app.color_dialogue import analyze


class ColorDialogueTests(unittest.TestCase):
    lines = [dict(start=i, end=i+1, text=str(i), role="discord", color="Brown")
             for i in (0, 2, 4, 6)]
    reply = dict(line=2, topic="Game", reason="Reply", method="подкол", category="dialogue")

    def test_blind_context(self):
        def chat(prompt, payload, schema):
            self.assertNotIn("Brown", str(payload))
            self.assertEqual(schema["properties"]["line"]["enum"], [2, 3])
            self.assertEqual([r[1] for r in payload["lines"]], ["до", "сцена", "сцена", "после"])
            return self.reply
        self.assertEqual(analyze(chat, self.lines, 2, 6)["anchor"], 2)

    def test_no_speech(self):
        self.assertEqual(analyze(self.fail, self.lines, 8, 9)["category"], "unknown")

    def test_invalid_output(self):
        for change in [dict(line=1), dict(line=True), dict(category="bad"), dict(reason=" ")]:
            with self.assertRaises(ValueError):
                analyze(lambda *_: dict(self.reply, **change), self.lines, 2, 6)

    def test_delivery_with_separate_voice_prediction(self):
        from app.color_dialogue import classify, DELIVERY_PROMPT
        model = {"calm": (0,) * 6, "dialogue": (1,) * 6, "dark": (.8,) * 6}
        case = dict(lines=self.lines, start=2, end=6, events=[], label="dark")

        def chat(prompt, payload, schema):
            self.assertEqual(prompt, DELIVERY_PROMPT)
            self.assertNotIn("dark", str(payload))
            return self.reply

        answer = classify(chat, case, True, model)
        self.assertEqual(answer["category"], "dialogue")
        self.assertEqual(answer["combined"], "calm")
        with self.assertRaises(ValueError):
            classify(chat, dict(case, events=None), True, model)
