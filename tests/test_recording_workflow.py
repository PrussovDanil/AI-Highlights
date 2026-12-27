import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from app.edit_classifier import predict_edits
from app.recording_cache import Checkpoints, atomic_json, join_motion, validate_block
from app.recording_priority import dialogue_windows, game_peaks, prioritize, review_batch
from app.recording_progress import progress_line, resume_gate


class RecordingTests(unittest.TestCase):
    def test_stop_requires_explicit_resume(self):
        with TemporaryDirectory() as root:
            folder = Path(root)
            stop = folder / "STOP"
            stop.touch()
            with self.assertRaises(RuntimeError):
                resume_gate(folder, False)
            self.assertTrue(stop.exists())
            resume_gate(folder, True)
            self.assertFalse(stop.exists())

    def test_integrity_and_provenance(self):
        with TemporaryDirectory() as root:
            a = Checkpoints(Path(root), {"version": 1})
            b = Checkpoints(Path(root), {"version": 2})
            check = lambda x: validate_block(x, "motion", 0, 1, "", 0)
            data = {"m": [1] * 9}
            a.put("one", data, check)
            self.assertEqual(a.get("one", check), data)
            b.root.mkdir()
            b.file("one").write_bytes(a.file("one").read_bytes())
            self.assertIsNone(b.get("one", check))
            a.file("two").write_bytes(a.file("one").read_bytes())
            self.assertIsNone(a.get("two", check))
            with self.assertRaises(ValueError):
                atomic_json(a.file("one"), {"m": float("nan")})
            self.assertEqual(a.get("one", check), data)
            a.file("one").write_bytes(b"{")
            self.assertIsNone(a.get("one", check))

    def test_clock_and_missing_blocks(self):
        block = {"m": [3] * 9}
        self.assertEqual(join_motion([(0, 1, block), (1, 2, block)], 2)[10:12], [0, 3])
        for blocks in [[], [(0, 1, block)], [(1, 2, block)], [(0, 2, block)]]:
            with self.assertRaises(ValueError):
                join_motion(blocks, 2)

    def test_audio_validation(self):
        data = dict(origin_seconds="300", samples=16000, vad=[], segments=[], unrecognized=[])
        validate_block(data, "asr", 300, 301, "discord", 2)
        with self.assertRaises(ValueError):
            validate_block(data, "vad", 0, 1, "discord", 2)
        with self.assertRaises(ValueError):
            validate_block(dict(db=[0]*9, events=[]), "events", 0, 1, "game", 3)

    def test_dialogue_context_is_not_a_target_twice(self):
        lines = [dict(role=r, start=t, text="Hello", review=[]) for t, r in
                 [(59, "microphone"), (60, "discord"), (61, "other"), (62, "game")]]
        windows = dialogue_windows(lines, {"hello": "greeting", "unused": "word"})
        self.assertEqual(windows[0]["target"], [1])
        self.assertEqual(windows[60]["target"], [2])
        self.assertEqual(len(windows[60]["lines"]), 2)
        self.assertEqual(list(windows[60]["terms"]), ["hello"])

    def test_only_bonus_no_veto(self):
        scenes = [dict(start=t, peak=t+1, end=t+10, scores={}) for t in (0, 10, 20)]
        rows = prioritize(scenes, [(0, False), (10, True), (11, True)], [[0]*4], [True])
        self.assertEqual([x["start"] for x in rows], [10, 0, 20])
        self.assertAlmostEqual(rows[0]["priority"] - rows[1]["priority"], .05)
        self.assertEqual(rows[1]["priority"], rows[2]["priority"])

    def test_no_placeholder_labels(self):
        self.assertEqual(predict_edits([[0]], [True], []), [])
        with self.assertRaises(ValueError):
            predict_edits([[0]], [None], [[1]])
        a = predict_edits([[0], [1]], [False, True], [[1]])
        b = predict_edits([[0], [1]], [False, True], [[1], [100]])
        self.assertAlmostEqual(a[0], b[0])

    def test_page_limit(self):
        rows = [dict(start=t, end=t+2) for t in range(50)]
        self.assertEqual(review_batch(rows), rows[:40:2])
        self.assertEqual(len(rows), 50)

    def test_progress_since_resume(self):
        p = dict(i=9, total=10, initial=8, step=2, label="ASR", started=0)
        sample = dict(t=120, cpu_c=50, gpu_c=44, state="ready")
        self.assertIn("~2 мин", progress_line(p, sample, 120))
        self.assertNotIn("CPU", progress_line(p, sample, 150))
        self.assertNotIn("~", progress_line(p, dict(sample, state="pause"), 120))
        self.assertLessEqual(len(progress_line(p, {}, 0, 8)), 8)

    def test_game_requires_all_signals(self):
        motion = [5]*600
        sound = [-40]*600
        motion[290:320] = [30]*30
        sound[290:320] = [-20]*30
        hits = [dict(role="game", peak=30, category="impact")]
        self.assertIn(30, [x["peak"] for x in game_peaks(hits, motion, sound)])
        self.assertFalse(game_peaks([], motion, sound))
        with self.assertRaises(ValueError):
            game_peaks(hits, motion, sound[:-2])
