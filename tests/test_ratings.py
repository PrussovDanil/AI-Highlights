import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from app.ratings import save


class RatingsTests(unittest.TestCase):
    selection = b'[{"start":1.23456,"end":9},{"start":10,"end":13}]'
    review = ("Оценки фрагментов\n1. 00:00:01.235 — 00:00:09.000 · 1/10 — шутка\n"
              "есть\n2. 00:00:10.000 — 00:00:13.000 · Без оценки")

    def test_repeat_and_edit(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.db"
            for score in (1, 1, 10):
                self.assertEqual(save(path, self.selection,
                                      self.review.replace("1/10", f"{score}/10")), 1)
            save(path, self.selection, self.review.replace("1/10 — шутка\nесть", "10/10"))
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT start_ms,score,comment FROM clip_ratings")
                                 .fetchall(), [(1235, 10, "шутка\nесть")])

    def test_invalid_batch_is_not_saved(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.db"
            for old, new in (("13.000", "13.001"), ("1/10", "11/10"), ("2.", "1.")):
                with self.assertRaises(ValueError):
                    save(path, self.selection, self.review.replace(old, new))
            self.assertFalse(path.exists())
