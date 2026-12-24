import unittest

from app.recording_eval import Case, LABELS, compare
from app.scene_roles import extract
from app.role_review import review


class RecordingTests(unittest.TestCase):
    def test_entire_session_excluded(self):
        cases = [Case(str(i), str(i // 3), (i % 2 == 0,)) for i in range(9)]
        labels = {row.key: LABELS[i % 3] for i, row in enumerate(cases)}
        cases.append(Case("extra", "0", (True,)))
        labels["extra"] = "unknown"
        first = compare(cases, labels)
        self.assertEqual(first["extra"]["train_size"], 6)
        self.assertEqual(first["4"]["train_size"], 6)
        second = compare(cases, labels | {"0": "speech", "2": "speech"})
        for k in ("0", "1", "2", "extra"):
            self.assertEqual(first[k], second[k])

    def test_invalid_samples(self):
        row = Case("k", "a", (True,))
        for rows in ([], [row], [row, row], [Case("k", "", (False,))]):
            with self.assertRaises(ValueError):
                compare(rows, {"k": "game"})

    def test_accident_then_goal(self):
        source = {"phrases": {"p1": ["A1", -6, "Я случайно забрал предмет"],
                              "p2": ["A1", -6, "Я хотел открыть дверь"],
                              "p3": ["A2", 1, "Ну ты даёшь!"]}}
        def chat(*args):
            return dict(goal="0", action="p1", result="p1", reaction="p3")
        r = extract(chat, source)
        self.assertEqual(r["suggested_goal"], "p2")
        self.assertNotIn("goal", r["accepted"])
        self.assertFalse(r["cause_confirmed"])
        self.assertEqual(review(source["phrases"], {})["explicit_pairs"],
                         [dict(goal="p2", reported_accident="p1")])
        self.assertEqual(review(source["phrases"], {"goal": "p1"})["flagged"],
                         {"goal": "implicit"})
        source["phrases"]["p2"][1] = -15
        self.assertIsNone(extract(chat, source)["suggested_goal"])
        self.assertEqual(review(source["phrases"], {})["explicit_pairs"], [])

    def test_hypothetical_and_wrong_speaker(self):
        source = {"phrases": {"p1": ["A1", -5, "Можно было добить"],
                              "p2": ["A2", 0, "Я хотел помочь"]}}
        def chat(*args):
            return dict(goal="0", action="0", result="p1", reaction="0")
        self.assertEqual(extract(chat, source)["accepted"], {})
        for key, value in [("goal", "p2"), ("reaction", "p1")]:
            with self.assertRaises(ValueError):
                extract(lambda *args: chat() | {key: value}, source)
