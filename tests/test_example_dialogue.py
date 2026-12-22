import unittest

from app.example_dialogue import CLASSES, Example, judge


class ExampleTests(unittest.TestCase):
    def test_blind_control(self):
        payload = dict(lines=[dict(id=1, at=0, text="Привет", channel="discord",
                                   note="hidden")], hud=[], cause="hidden")
        demos = [Example("elsewhere", "Текст", label, "Пояснение") for label in CLASSES]
        calls = []

        def chat(prompt, body, schema):
            self.assertNotIn("hidden", str(body))
            calls.append((prompt, body))
            return dict(without_game="yes", without_speech="no", line="1",
                        cause="speech", reason="Игра слов")

        for items in ([], demos):
            self.assertEqual(judge(chat, "here", payload, [], items)["cause"], "speech")
        self.assertEqual(calls[0][0], calls[1][0])
        self.assertEqual(calls[0][1]["target"], calls[1][1]["target"])
        self.assertEqual(calls[0][1]["examples"], [])
        self.assertEqual(len(calls[1][1]["examples"]), 3)
        with self.assertRaises(ValueError):
            judge(chat, "elsewhere", payload, [], demos)
        with self.assertRaises(ValueError):
            judge(chat, "here", payload, [], demos[:2])
        self.assertEqual(len(calls), 2)

    def test_no_line_and_invalid_reply(self):
        vote = dict(without_game="no", without_speech="yes", line="0", cause="game", reason="")
        payload = dict(lines=[], hud=[])
        result = judge(lambda *args: vote, "a", payload, [])
        self.assertEqual(result["cause"], "unknown")
        self.assertEqual(result["raw"]["cause"], "game")
        with self.assertRaises(ValueError):
            judge(lambda *args: dict(vote, line="2"), "a", payload, [])
