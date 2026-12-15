import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from app.moments import join_wordplay
from app.scene_review import write_shortlist
from app.shortlist import decisions, shortlist


class ShortlistTests(unittest.TestCase):
    def test_short_blocks_and_hard_limit(self):
        rows = [dict(start=a, end=b, peak=(a+b)/2, keep=True)
                for a,b in [(0,30), (35,60), (65,90), (89,160), (159,200), (230,380)]]
        blocks = shortlist(rows, [], 0, 400)
        self.assertEqual([(b["start"], b["end"]) for b in blocks[:2]], [(0,60), (65,160)])
        self.assertTrue(all(b["end"]-b["start"] <= 120 for b in blocks))
        self.assertEqual([p for b in blocks for p in b["picks"]], rows)
        for b in blocks:
            for p in b["picks"]:
                self.assertTrue(b["start"] <= p["peak"] < b["end"])

    def test_long_takes_preserve_source_and_marks(self):
        rows = [dict(start=t, end=t+3, peak=t+1, keep=True) for t in (2, 25, 50)]
        blocks = shortlist(rows, [], 0, 60)
        self.assertEqual([(b["start"], b["end"]) for b in blocks], [(2, 28), (50, 53)])
        self.assertEqual(len(shortlist(rows, [], 0, 60, gap=0)), 3)
        full, = shortlist(rows, [], 0, 60, whole_window=True)
        self.assertEqual((full["start"], full["end"], full["picks"]), (0, 60, rows))
        self.assertFalse(shortlist([], [], 0, 60, whole_window=True))
        with self.assertRaises(ValueError):
            shortlist(rows, [], 0, 60, gap=-1)

    def test_sound_alike_reply(self):
        scenes = [dict(start=t, end=t+10, score=50, reasons=[], doubts=[]) for t in (0, 10)]
        lines = [dict(start=8, role="discord", text="Команда?"),
                 dict(start=12, role="microphone", text="Не команда, а команда!")]
        self.assertEqual(len(join_wordplay(scenes, lines)), 2)
        lines[0]["text"] = "Оплата?"
        lines[1]["text"] = "Доплата!"
        self.assertEqual(len(join_wordplay(scenes, lines)), 1)
        lines[1]["review"] = ["timing"]
        self.assertEqual(len(join_wordplay(scenes, lines)), 2)

    def test_context_and_distinct_cues(self):
        rows = [dict(start=t, end=t+3, peak=t+1, keep=k, source="user_review",
                     comment="<script>", rank=i)
                for i, (t,k) in enumerate([(2, True), (4, True), (10, None), (12, False)], 1)]
        groups = shortlist(rows, [dict(start=0, end=3)], 1, 20)
        self.assertEqual(len(groups), 1)
        self.assertEqual((groups[0]["start"], groups[0]["end"]), (1, 7))
        with tempfile.TemporaryDirectory() as folder:
            html = write_shortlist(Path(folder), groups, {}).read_text(encoding="utf8")
            self.assertEqual(html.count("<audio "), 1)
            self.assertEqual(html.count("<button data-at"), 2)
            self.assertIn("&lt;script&gt;", html)
            video = write_shortlist(Path(folder), groups, {}, video=True).read_text(encoding="utf8")
            self.assertIn('src="01.mp4"', video)
            self.assertEqual(video.count('aria-pressed="false"'), 10)
            self.assertIn('>10</button>', video)
            self.assertIn('data-time="00:00:01.000 — 00:00:07.000"', video)

    def test_feedback_integrity(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ratings.json"
            report = dict(start=0, end=10, manifest_sha256="m", transcript_sha256="t",
                          scenes=[dict(start=2, end=4, peak=3)])
            raw = json.dumps(report).encode()
            path.with_name("scenes.json").write_bytes(raw)
            data = dict(source="user_review", scenes_sha256=hashlib.sha256(raw).hexdigest(),
                        labels=[dict(rank=1, start_ms=2000, end_ms=4000, keep=True)])
            path.write_text(json.dumps(data))
            self.assertTrue(decisions(path, "m", "t")[0]["keep"])
            with self.assertRaises(ValueError):
                decisions(path, "m", "other")
            path.with_name("scenes.json").write_bytes(raw+b" ")
            with self.assertRaises(ValueError):
                decisions(path, "m", "t")
