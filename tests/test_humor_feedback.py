import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from app.humor_feedback import HEADER, profile
from app.humor_page import write_page
from app.ratings import save


class HumorFeedbackTests(unittest.TestCase):
    selection = b'[{"start":1,"end":2},{"start":3,"end":4}]'
    row = ("2. 00:00:03.000 — 00:00:04.000 · юмор 8 · монтаж 5 · тип Подкол, "
           "Игра слов · контекст Начать раньше — Это отсылка")

    def test_multi_and_partial(self):
        with TemporaryDirectory() as tmp:
            db = Path(tmp)/"test.db"
            text = HEADER+"\n"+self.row
            for _ in range(2):
                self.assertEqual(save(db, self.selection, text), 1)
            with closing(sqlite3.connect(db)) as con:
                p = profile(con)
                self.assertEqual(p["Подкол"]["humor"], dict(count=1, average=8))
                self.assertEqual(p["Игра слов"]["edit"]["average"], 5)
                self.assertEqual(con.execute("SELECT position, context FROM clip_details").fetchone(),
                                 (2, "Начать раньше"))
                save(db, self.selection, text.replace("Подкол, Игра слов", "Абсурд")
                     .replace("юмор 8", "юмор –").replace("монтаж 5", "монтаж –"))
                self.assertEqual(profile(con), {"Абсурд": p["Подкол"]})

    def test_reject(self):
        with TemporaryDirectory() as tmp:
            db = Path(tmp)/"test.db"
            for old, new in [("юмор 8", "юмор 11"), ("Подкол", "Без шутки"),
                             ("Подкол", "Игра слов"), ("03.000", "03.001"),
                             ("Игра слов", "Что-то"), ("2.", "3.")]:
                with self.assertRaises(ValueError):
                    save(db, self.selection, HEADER+"\n"+self.row.replace(old, new))
            self.assertFalse(db.exists())

    def test_no_assumed_label(self):
        with TemporaryDirectory() as tmp:
            db = Path(tmp)/"test.db"
            save(db, self.selection, HEADER+"\n"+self.row.replace("Подкол, Игра слов", "–"))
            with closing(sqlite3.connect(db)) as con:
                self.assertFalse(profile(con))

    def test_selection(self):
        with TemporaryDirectory() as tmp:
            selection = Path(tmp)/"picks.json"
            selection.write_bytes(self.selection)
            page = Path(tmp)/"review"/"review.html"
            with self.assertRaises(ValueError):
                write_page(selection, [2, 2], page)
            (Path(tmp)/"02.mp4").touch()
            write_page(selection, [2], page)
            html = page.read_text("utf8")
            self.assertIn('src="../02.mp4"', html)
            self.assertIn('data-id="2"', html)
