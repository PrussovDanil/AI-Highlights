import tempfile
import unittest
from pathlib import Path

from app.personal import choose, history, mixed_selection, preference_profile, quotas, rank
from app.ratings import save


def scene(t: int, score: int = 50) -> dict:
    return dict(start=t, end=t+5, peak=t+2, score=score)


class PersonalTests(unittest.TestCase):
    def test_transfer_does_not_exclude_same_time_on_another_recording(self):
        prior = [dict(scene(0), rating=10), dict(scene(10), rating=1),
                 dict(scene(20), rating=None)]
        laugh = dict(role="discord", category="laughter", peak=2, score=.1)
        profile = preference_profile(prior, [laugh], .1)
        self.assertEqual(profile, (((1, False), 10), ((0, False), 1)))
        new = rank([scene(0), scene(10), scene(20)], [dict(laugh, peak=12)],
                   [dict(scene(20), rating=None)], .1, transferred=profile)
        self.assertEqual([c["start"] for c in new], [10, 0])
        self.assertGreater(new[0]["adjustment"], 0)
        self.assertLess(new[1]["adjustment"], 0)

    def test_mixed_quotas_and_neutral_unseen(self):
        self.assertEqual(quotas(15), (9, 4, 2))
        self.assertEqual(quotas(20), (12, 5, 3))
        with self.assertRaises(ValueError):
            quotas(0)
        pool = rank([scene(i * 10) for i in range(20)], [], [], .1)
        picks = mixed_selection(pool, rough=[(180, 200)], final=[(190, 195)])
        for name, size in zip(("preferred", "discovery", "experimental"), (9, 4, 2)):
            self.assertEqual(sum(c["bucket"] == name for c in picks), size)
        self.assertEqual([c["edit_bonus"] for c in picks[-2:]], [4, 10])
        self.assertTrue(all(c["edit_bonus"] == 0 for c in picks[:-2]))
        self.assertTrue(all(c["outside_edits"] for c in picks if c["bucket"] == "discovery"))
        self.assertTrue(all("bucket" not in c for c in pool))

    def test_mixed_fallback_respects_gap(self):
        pool = rank([scene(i * 5) for i in range(40)], [], [], .1)
        picks = mixed_selection(pool, rough=[], final=[(0, 200)], gap=2)
        self.assertEqual(len(picks), 15)
        self.assertEqual(sum(c["bucket"] == "fallback" for c in picks), 6)
        self.assertTrue(all(a["end"] + 2 <= b["start"] for a,b in zip(picks, picks[1:])))
        with self.assertRaises(ValueError):
            mixed_selection(pool, rough=[(5, 2)], final=[])

    def test_ratings_shift_priority_but_leave_quiet_slot(self):
        prior = [dict(scene(0), rating=10), dict(scene(10), rating=1)]
        events = [dict(role="discord", category="laughter", peak=t, score=.1)
                  for t in (2, 32, 42)]
        pool = [scene(20, 51), scene(30), scene(40), scene(1)]
        ranked = rank(pool, events, prior, .1)
        self.assertEqual([c["start"] for c in ranked], [30, 40, 20])
        self.assertEqual([c["start"] for c in choose(ranked, 2, 1)], [20, 30])
        self.assertEqual(pool[0]["score"], 51)

    def test_no_ratings_and_overlap(self):
        ranked = rank([scene(8), scene(10), scene(15)], [], [], .1)
        self.assertEqual([c["start"] for c in choose(ranked)], [8, 15])
        self.assertTrue(all(c["adjustment"] == 0 for c in ranked))
        with self.assertRaises(ValueError):
            rank([dict(scene(0), end=121)], [], [], .1)

    def test_history_blocks_unscored_and_ignores_other_reviews(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "picks.json"
            db = Path(folder) / "ratings.db"
            path.write_bytes(b'[{"start":0,"end":5},{"start":5,"end":10}]')
            save(db, path.read_bytes(), "Оценки фрагментов\n"
                 "1. 00:00:00.000 — 00:00:05.000 · 9/10\n"
                 "2. 00:00:05.000 — 00:00:10.000 · Без оценки")
            prior = history(db, [path, path])
            self.assertEqual([c["rating"] for c in prior], [9, None])
            self.assertEqual(len(rank([scene(5), scene(10)], [], prior, .1)), 1)
            path.write_bytes(b"[]")
            with self.assertRaises(ValueError):
                history(db, [path])
