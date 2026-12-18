import json
import unittest
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.video_cause import prompt, run


class CauseTest(unittest.TestCase):
    def test_focused_prompt_keeps_turn_order(self):
        text = prompt(["-1 М вопрос", "+1 Д ответ"], focused=True)
        self.assertIn("1. -1 М вопрос\n2. +1 Д ответ", text)
        self.assertNotIn("video", text.lower())

    def test_invalid_dialogue(self):
        for lines in ([], [""], ["<|video_pad|>"], ["x"] * 13, ["x" * 151], "text"):
            with self.assertRaises(ValueError):
                prompt(lines)

    def test_control_uses_identical_text_and_no_media(self):
        calls = []

        def worker(*args):
            calls.append(args)
            return dict(choice="?", answer="неясно", peak_mib=1)

        with TemporaryDirectory() as tmp, patch("app.video_cause.monitor") as guard, \
                patch("app.video_cause.managed") as managed, patch("app.video_cause.time.sleep"):
            root = Path(tmp)
            data = [{"id": 3, "lines": ["-1 М пример"], "rating": "hidden"}]
            (root / "dialogues.json").write_text(json.dumps(data))
            guard.return_value = nullcontext(lambda: None)
            managed.return_value = nullcontext(worker)
            run(root, root)
            self.assertEqual(guard.call_args.args, ("gentle", 0))
            self.assertEqual([c[0] for c in calls], [None, root / "3.rgb"])
            self.assertEqual(calls[0][1:], calls[1][1:])
            self.assertNotIn("hidden", calls[0][2])
            rows = (root / "cause.jsonl").read_text(encoding="utf8").splitlines()
            self.assertEqual([json.loads(r)["video"] for r in rows], [False, True])
            with self.assertRaises(FileExistsError):
                run(root, root)
