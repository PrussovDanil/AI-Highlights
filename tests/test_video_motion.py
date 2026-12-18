import unittest
import json
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.video_motion import choice, prepare, question, run


class MotionTest(unittest.TestCase):
    def test_prompt_has_no_answer(self):
        self.assertIn("A: one. B: two.", question(["one", "two"]))
        for invalid in ([], ["a"], ["a", " a"], [" ", "b"]):
            with self.assertRaises(ValueError):
                question(invalid)

    def test_only_explicit_choices(self):
        self.assertEqual(choice("**B**. The screen changes"), "B")
        self.assertEqual(choice("Option A: smoke"), "A")
        self.assertEqual(choice("Both"), "?")
        self.assertEqual(choice("unknown, possibly A"), "?")

    def test_bad_video_rejected_before_import(self):
        with self.assertRaises(ValueError):
            prepare(None, "smol", b"", False, "test")

    def test_same_question_reversed_key_and_no_overwrite(self):
        calls = []

        def worker(path, reverse, prompt):
            calls.append((path, reverse, prompt))
            return {"choice": "A", "peak_mib": 1}

        with TemporaryDirectory() as tmp, patch("app.video_motion.monitor") as monitor, \
                patch("app.video_motion.managed") as managed, patch("app.video_motion.time.sleep"):
            root = Path(tmp)
            (root / "inputs.json").write_text('[{"id": 2}, {"id": 1}]')
            (root / "questions.json").write_text('[["x", "y"], ["z", "w"]]')
            monitor.return_value = nullcontext(lambda: None)
            managed.return_value = nullcontext(worker)
            run(root, "smol", root)
            self.assertEqual(monitor.call_args.args, ("gentle", 0))
            results = (root / "smol.jsonl").read_text().splitlines()
            self.assertEqual([json.loads(r)["expected"] for r in results], list("ABBA"))
            self.assertEqual([r[1] for r in calls], [False, True] * 2)
            self.assertEqual(calls[0][2], calls[1][2])
            with self.assertRaises(FileExistsError):
                run(root, "smol", root)
            (root / "questions.json").unlink()
            run(root, "smol", root, describe=True)
            free = (root / "smol-free.jsonl").read_text().splitlines()
            self.assertEqual(len(free), 2)
            for row in free:
                self.assertNotIn("expected", json.loads(row))
                self.assertNotIn("choice", json.loads(row))
