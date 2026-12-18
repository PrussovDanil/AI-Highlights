import unittest

from app.joke_explanation import evidence, explain


class ExplanationTests(unittest.TestCase):
    def test_blind(self):
        scene = dict(start=2, end=7, peak=4, rating=9)
        line = dict(start=1, end=4, role="discord", text="Текст", rating=7)
        laugh = dict(role="microphone", category="laughter", score=.3, peak=5)
        result = evidence(scene, [line, dict(line, review=True)],
                          [laugh, laugh, dict(laugh, peak=7), dict(laugh, role="game"),
                           dict(laugh, peak=6, feedback="rejected")], .1)
        self.assertEqual(result, {"реплики": [[1, 2, 4, "discord", "Текст"]],
                                  "пики смеха": [[5, "microphone"]]})

    def test_explanation(self):
        data = {"реплики": [1, 2], "пики смеха": []}
        reply = dict(тип="подкол", начало=1, развязка=2, шутка="а", подкол="б",
                     реакция="в", монтаж="г", интерес=5)
        self.assertEqual(explain(lambda *args: reply, data), reply)
        for changes in [dict(начало=2, развязка=1), dict(развязка=3), dict(интерес=True),
                        dict(тип="другое"), dict(шутка=""), dict(extra=0)]:
            with self.assertRaises(ValueError):
                explain(lambda *args: dict(reply, **changes), data)
        with self.assertRaises(ValueError):
            explain(self.fail, {"реплики": []})

    def test_anchor_excludes_later_and_distant_speech(self):
        from app.joke_explanation import anchors
        turns = [[1, 1, 2, "discord", "Вопрос"], [2, 3, 4, "microphone", "Ответ"],
                 [3, 4.1, 5, "microphone", "После"]]
        data = {"реплики": turns, "пики смеха": [[4.7, "discord"], [12, "discord"]]}
        self.assertEqual(anchors(data), [dict(peak=4.7, track="discord",
                                            delay=.7, turns=turns[:2])])
