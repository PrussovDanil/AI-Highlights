import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from app.humor_feedback import HEADER, profile
from app.humor_page import write_page
from app.ratings import save


class HumorFeedbackTests(unittest.TestCase):
    def test_cause_only_preserves_previous_ratings(self):
        with TemporaryDirectory() as tmp:
            db = Path(tmp)/"test.db"
            save(db, self.selection, HEADER+"\n"+self.row)
            blank = (HEADER+"\n2. 00:00:03.000 — 00:00:04.000 · юмор – · монтаж –"
                     " · тип – · контекст –")
            for cause in ("Неясно", "Смеха нет", "Игра и реплика"):
                save(db, self.selection, blank+" · причина "+cause)
            save(db, self.selection, blank)
            with self.assertRaises(ValueError):
                save(db, self.selection, blank+" · причина Ошибка")
            with closing(sqlite3.connect(db)) as con:
                self.assertEqual(con.execute("SELECT cause FROM clip_laugh_causes").fetchall(),
                                 [("Игра и реплика",)])
                self.assertEqual(con.execute("SELECT humor,edit FROM edit_tiers").fetchone(), (8, 5))
                self.assertEqual(con.execute("SELECT count(*) FROM clip_types").fetchone(), (2,))

    def test_cause_page(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/"picks.json"
            (p.parent/"01.mp4").touch()
            page = p.parent/"form"/"review.html"
            p.write_bytes(b'[{"start":10,"end":20,"onset":18}]')
            write_page(p, [1], page, focus_cause=True)
            html = page.read_text("utf8")
            self.assertIn('data-seek="3.000"', html)
            self.assertIn('data-key="cause"', html)
            self.assertIn("Можно оставить только голосовое пояснение", html)
            self.assertIn("cause.length || c.dataset.voice==='saved'", html)
            self.assertIn("else delete c.dataset.voice", html)
            p.write_bytes(b'[{"start":10,"end":20,"onset":20}]')
            with self.assertRaises(ValueError):
                write_page(p, [1], page, focus_cause=True)

    def test_optional_editing_potential(self):
        with TemporaryDirectory() as tmp:
            db = Path(tmp)/"test.db"
            legacy = HEADER+"\n"+self.row
            marked = legacy.replace(" — Это", " · Можно обыграть при монтаже Да — Это")
            save(db, self.selection, legacy)
            with closing(sqlite3.connect(db)) as con:
                query = "SELECT position,potential FROM clip_potential"
                self.assertEqual(con.execute("SELECT tier FROM edit_tiers").fetchone(), ("reserve",))
                save(db, self.selection, marked)
                save(db, self.selection, legacy)
                self.assertEqual(con.execute(query).fetchall(), [(2, 1)])
                save(db, self.selection, marked.replace(" Да —", " Нет —"))
                self.assertEqual(con.execute(query).fetchall(), [(2, 0)])
                self.assertEqual(con.execute("SELECT tier FROM edit_tiers").fetchone(), ("reserve",))
                self.assertEqual(con.execute("SELECT score,comment FROM clip_ratings").fetchone(),
                                 (5, "Это отсылка"))
                with self.assertRaises(ValueError):
                    save(db, self.selection, marked.replace(" Да —", " Иногда —"))

    def test_edit_tiers_follow_changes(self):
        with TemporaryDirectory() as tmp:
            db = Path(tmp)/"test.db"
            for value, expected in [("–", None), ("4", "skip"), ("5", "reserve"),
                                    ("6", "main"), ("10", "main"), ("1", "skip")]:
                save(db, self.selection, HEADER+"\n"+self.row.replace("монтаж 5", "монтаж "+value))
                with closing(sqlite3.connect(db)) as con:
                    self.assertEqual(con.execute("SELECT tier FROM edit_tiers").fetchone(), (expected,))

    def test_potential_only(self):
        with TemporaryDirectory() as tmp:
            db = Path(tmp)/"test.db"
            text = (HEADER+"\n1. 00:00:01.000 — 00:00:02.000 · юмор – · монтаж –"
                    " · тип – · контекст – · Можно обыграть при монтаже Нет")
            save(db, self.selection, text)
            with closing(sqlite3.connect(db)) as con:
                self.assertEqual(con.execute("SELECT potential FROM clip_potential").fetchone(), (0,))
                self.assertIsNone(con.execute("SELECT score FROM clip_ratings").fetchone()[0])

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

    def test_paginate_all_qualifying_scenes(self):
        from app.humor_page import write_pages
        import json
        with TemporaryDirectory() as tmp:
            selection = Path(tmp)/"picks.json"
            selection.write_text(json.dumps([dict(start=i, end=i+1) for i in range(43)]))
            page = Path(tmp)/"review"/"review.html"
            ids = list(range(43, 0, -1))
            for i in ids:
                (Path(tmp)/f"{i:02}.mp4").touch()
            with self.assertRaises(ValueError):
                write_pages(selection, ids+[43], page)
            pages = write_pages(selection, ids, page)
            html = [p.read_text("utf8") for p in pages]
            self.assertEqual([s.count("<video ") for s in html], [20, 20, 3])
            for j, i in enumerate(ids):
                self.assertIn(f'data-id="{i}"', html[j//20])
            with self.assertRaises(FileExistsError):
                write_pages(selection, ids, page)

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
            self.assertNotIn('data-key="potential"', html)
            self.assertNotIn('Можно обыграть при монтаже', html)
            self.assertIn('Творческий резерв', html)
            self.assertIn('Основная подборка', html)
            self.assertNotIn('>Достаточно</button>', html)
            self.assertIn('>Начать раньше</button>', html)
            self.assertIn('>Продлить</button>', html)
            self.assertIn("reviewContext(c)", html)

    def test_default_and_archived_missing_context(self):
        from app.humor_feedback import parse
        groups = [dict(start=1,end=2),dict(start=3,end=4)]
        for label, expected in [('Достаточно', 'Достаточно'), ('–', None), ('Продлить', 'Продлить')]:
            text = HEADER + "\n" + self.row.replace("Начать раньше", label)
            self.assertEqual(parse(groups, text)[0][7], expected)
