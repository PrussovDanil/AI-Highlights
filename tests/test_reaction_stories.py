import unittest

from app.reaction_stories import stories


def window(t, start=None):
    return dict(peak=t, start=t-16 if start is None else start, end=t+10)


def laugh(t):
    return dict(peak=t, role="microphone", category="laughter", score=.3, tier="confident")


def speech(t):
    return dict(start=t, end=t+1, role="discord", text=f"Парадокс под башней {t}")


class StoryTests(unittest.TestCase):
    def test_early_and_original_cut(self):
        first = window(30, 26)
        out = stories([first], [speech(17)], [laugh(30)], 80)
        self.assertEqual(out[0]["start"], 16.7)
        self.assertEqual(out[0]["parts"][0]["start"], 26)
        self.assertEqual(first["start"], 26)

    def test_merge_preserves_best_rank_and_all_parts(self):
        rows = [window(42), window(83), window(30)]
        result = stories(rows, [speech(28), speech(41)], [laugh(30), laugh(42)], 100)
        self.assertEqual([r["peak"] for r in result], [42, 83])
        self.assertEqual([r["peak"] for r in result[0]["parts"]], [30, 42])
        self.assertEqual((result[0]["start"], result[0]["end"]), (14, 52))

    def test_no_merging_by_time_alone(self):
        rows = [window(30), window(40)]
        result = stories(rows, [], [laugh(30), laugh(40)], 60)
        self.assertEqual(len(result), 2)
        self.assertEqual(stories(rows, [], [], 60), rows)
        self.assertEqual(stories(rows, [], [dict(laugh(30), feedback="rejected")], 60), rows)

    def test_bounded_story_and_invalid_window(self):
        times = list(range(30, 151, 10))
        out = stories([window(t) for t in times], [speech(t-1) for t in times],
                      [laugh(t) for t in times], 170)
        self.assertGreater(len(out), 1)
        self.assertTrue(all(0 <= r["start"] < r["end"] <= r["start"] + 120 for r in out))
        self.assertEqual(sum(len(r.get("parts", [r])) for r in out), len(times))
        with self.assertRaises(ValueError):
            stories([window(60)], [], [], 65)
