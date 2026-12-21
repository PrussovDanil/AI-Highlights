import unittest

from app.laugh_cause import infer


class CauseTests(unittest.TestCase):
    def setUp(self):
        self.group = [dict(start=10, role="microphone"), dict(start=12, role="discord")]
        self.line = dict(start=8, end=9, role="discord", text="А ты попробуй")
        self.link = dict(link="exchange", response=8)

    def test_first_track_and_interruption(self):
        self.assertEqual(infer([self.line], self.group, self.link)["kind"], "dialogue")
        for other in (dict(self.line, role="microphone", start=9, end=11),
                      dict(self.line, start=9, end=9.5)):
            self.assertEqual(infer([other, self.line], self.group, self.link)["kind"], "unknown")
        self.assertEqual(infer([dict(self.line, review=True)], self.group, self.link)["kind"], "unknown")

    def test_explanation_is_not_setup(self):
        later = dict(self.line, start=11, end=13, text="Ульт не сработал")
        cause = infer([later], self.group, self.link)
        self.assertEqual(cause["kind"], "game_report")
        self.assertEqual(cause["explanation"], 11)
        self.assertIsNone(cause["speech"])
        self.assertEqual(infer([self.line, later], self.group, self.link)["kind"], "mixed")

    def test_inside_utterance(self):
        line = dict(self.line, end=13, text="Сколько? 42. Ульт не сработал",
                    words=[dict(start=8, end=9, word="Сколько?"),
                           dict(start=9, end=9.5, word="42"),
                           dict(start=11, end=13, word="Ульт не сработал")])
        self.assertEqual(infer([line], self.group, {})["kind"], "self_answer")
        line["words"][1]["end"] = 10.5
        self.assertEqual(infer([line], self.group, {})["kind"], "unknown")
