import unittest

from app.dialogue_rank import dialogue_cues, dialogue_order


class DialogueTest(unittest.TestCase):
    def test_cues(self):
        scene = dict(start=0, peak=13, end=20)
        lines = [dict(role="microphone", start=1, end=3, text="Ой, я упал"),
                 dict(role="discord", start=4, end=6, text="Я упал раньше"),
                 dict(role="microphone", start=14, end=18, text="Думал выиграю, а вышло наоборот")]
        self.assertEqual(dialogue_cues(scene, lines[::-1]), (True, True))
        lines[1]["text"] = "Я упал"
        lines[2]["review"] = ["timing"]
        self.assertEqual(dialogue_cues(scene, lines), (False, False))
        lines[1].update(role="microphone", text="Я упал раньше")
        self.assertFalse(any(dialogue_cues(scene, lines)))

    def test_order(self):
        cues = [(False, False)] * 4
        self.assertEqual(dialogue_order([3, 2, 1, 0], [2, 3, 1, 0], [1, 3, 2, 0], cues),
                         [1, 0, 2, 3])
        with self.assertRaises(ValueError):
            dialogue_order([1], [2], [float("nan")], cues[:1])

    def test_credit_is_bounded_and_not_doubled(self):
        a = list(range(10, 0, -1))
        cues = [(False, False)] * 10
        cues[4] = (True, True)
        self.assertEqual(dialogue_order(a, a, a, cues), [0, 1, 2, 4, 3, 5, 6, 7, 8, 9])

    def test_ignore_late_and_truncated_replies(self):
        scene = dict(start=0, peak=10, end=15)
        lines = [dict(role="microphone", start=1, end=3, text="Я упал"),
                 dict(role="discord", start=8, end=9, text="Я упал раньше"),
                 dict(role="discord", start=11, end=16, text="Думал успею, но опоздал")]
        self.assertEqual(dialogue_cues(scene, lines), (False, False))
        with self.assertRaises(ValueError):
            dialogue_cues(dict(scene, peak=15), lines)
