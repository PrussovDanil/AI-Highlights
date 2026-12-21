import unittest

from app.sequence_comparison import compare_windows, paired_counts


def tiles():
    return [dict(start=9.5+4*i, end=15.5+4*i, abilities=[], team_kills=[],
                 event_links=[]) for i in range(8)]


class ComparisonTest(unittest.TestCase):
    def test_boundaries_and_duplicate_seams(self):
        windows = tiles()
        for tile in windows:
            for t in [10, 20, 30, 36, 38, 40]:
                if tile["start"] <= t < tile["end"]:
                    tile["abilities"].append(dict(at=t, slot=1))
        result = compare_windows(40, windows)
        self.assertEqual([len(v) for v in result.values()], [2, 3, 4, 5])
        self.assertEqual([s["at"] for s in result[4]], [36, 38])
        self.assertEqual(len(result[30][-1]["events"]), 1)

    def test_background_is_separate_and_simultaneous_is_one_step(self):
        windows = tiles()
        windows[7]["abilities"] = [dict(at=39, slot=3)]
        windows[7]["team_kills"] = [dict(at=39, player_credit="unknown")]
        control = compare_windows(40, windows)
        self.assertFalse(any(control.values()))
        windows[4]["event_links"] = [dict(at=26, event="death")]
        hit = compare_windows(40, windows)
        counts = paired_counts([(hit, control), (hit, hit)])
        self.assertEqual(counts[10]["reactions"], 0)
        self.assertEqual(counts[20], dict(total=2, reactions=2, background=1,
                                         reaction_only=1, background_only=0))

    def test_incomplete_or_misaligned(self):
        with self.assertRaises(ValueError):
            compare_windows(40, tiles()[:-1])
        with self.assertRaises(ValueError):
            compare_windows(41, tiles())
        with self.assertRaises(ValueError):
            paired_counts([])

    def test_optional_final_gap(self):
        windows = tiles()
        windows[4]["abilities"] = [dict(at=27, slot=1)]
        windows[6]["abilities"] = [dict(at=35, slot=4)]
        self.assertTrue(compare_windows(40, windows)[20])
        self.assertFalse(compare_windows(40, windows, max_gap=4)[20])
        self.assertTrue(compare_windows(40, windows, max_gap=5)[20])
