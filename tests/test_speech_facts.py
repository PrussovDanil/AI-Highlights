import unittest
from unittest.mock import Mock

from app.speech_facts import dialogue, extract, references, review_phrases


class SpeechFactsTests(unittest.TestCase):
    def setUp(self):
        self.lines = [dict(at=-2, channel="microphone", text="Я упал, хотел взлететь. Не взял мяч!",
                           comment="hidden"), dict(at=0, channel="discord", text="Я поймал мяч.")]

    def test_preserves_order_and_times(self):
        whole, split = [dialogue(self.lines, flag) for flag in (False, True)]
        self.assertEqual(split[0]["phrases"], ["Я упал,", "хотел взлететь.", "Не взял мяч!"])
        self.assertEqual(whole[0]["phrases"], [" ".join(split[0]["phrases"])])
        self.assertEqual(split[0]["at"], -2)
        self.assertNotIn("hidden", str(split))

    def test_filters_guesses_other_voice_and_dropped_negation(self):
        chat = Mock(return_value=dict(goal="хотел взлететь", action="Я поймал мяч",
                                      result="взял мяч", missed="попал в воду"))
        result = extract(chat, self.lines, split=True)
        self.assertEqual(result["refs"], dict(goal=[1], action=[], result=[], missed=[]))
        self.assertFalse(result["cause_confirmed"])
        self.assertNotIn("hidden", str(chat.call_args))

    def test_repeated_support_and_boundaries(self):
        rows = dialogue(self.lines * 2, False)
        self.assertEqual(references("НЕ взял мяч", rows), [1, 3])
        for text in ("?", "упал", "я упа", "мяч я", "упал взлететь"):
            self.assertEqual(references(text, rows), [])

    def test_invalid_source(self):
        for change in (dict(channel="game"), dict(text="  ")):
            with self.assertRaises(ValueError):
                dialogue([self.lines[0] | change], True)

    def test_review_only_preserves_order_and_negation(self):
        lines = [self.lines[0] | dict(text="Я случайно упал, я не хотел прыгать. Можно было уйти."),
                 self.lines[1] | dict(text="Я не ожидал.")]
        hits = review_phrases(lines)
        self.assertEqual([h["tags"] for h in hits], [["accident"], ["intention"], ["possibility"]])
        self.assertEqual(hits[1]["phrase"], "я не хотел прыгать.")
        self.assertTrue(all(h["at"] == -2 for h in hits))
