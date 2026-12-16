import tempfile
import unittest
from pathlib import Path

from app.personal import choose, history, rank
from app.ratings import save


def scene(t: int, score: int = 50) -> dict:
    return dict(start=t, end=t+5, peak=t+2, score=score)


class PersonalTests(unittest.TestCase):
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
