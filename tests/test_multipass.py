import json
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from app import multipass as mp, night
from app.review_report import checks, render


class MultiPassTests(unittest.TestCase):
    def setUp(self):
        self.lines = [dict(channel="microphone", at=-4, text="Тауэр добил, бежал.", cause="secret"),
                      dict(channel="discord", at=0, text="Да <x>")]
        self.terms = mp.glossary("deadlock", {"unused": "private"})
        self.source = mp.evidence(self.lines, self.terms)

    def test_terms_are_scoped_and_literal(self):
        self.assertEqual(self.source["terms"], {"тауэр": "башня"})
        self.assertEqual(self.source["phrases"]["p1"], ["A1", -4, "Тауэр добил,"])
        self.assertNotIn("secret", str(self.source))
        self.assertNotIn("private", str(self.source))
        self.assertNotIn("тауэр", mp.glossary("r6siege", {}))
        for bad in ({"a": "x\ny"}, {"": "x"}, {"x": "<|im_end|>"}):
            with self.assertRaises(ValueError):
                mp.glossary("general", bad)

    def test_direct_control_and_missing_support(self):
        chat = Mock(side_effect=lambda *_: dict(ref="0", why="?", cause="speech"))
        for stage in ("plain", "hinted"):
            self.assertEqual(mp.step(chat, stage, self.source)["cause"], "unknown")
        a, b = [c.args for c in chat.call_args_list]
        self.assertEqual(a[0], b[0])
        self.assertEqual(a[1] | {"terms": self.source["terms"]}, b[1])
        self.assertEqual(a[2], b[2])

    def test_dialogue_cannot_assign_a2_goal(self):
        chat = Mock(return_value=dict(goal="p3", action="0", outcome="0", missed="0"))
        with self.assertRaises(ValueError):
            mp.step(chat, "roles", self.source)

    def test_independent_edit(self):
        chat = Mock(return_value=dict(setup="p3", reaction="p1", decision="review", note="test"))
        edit = mp.step(chat, "edit", self.source, {"goal": "p1"})
        self.assertNotIn("roles", chat.call_args.args[1])
        self.assertTrue(any("порядок" in f for f in checks(self.source, {"edit": edit}, {})))

    def test_same_category_different_support(self):
        own = dict(linked=dict(cause="game", contrast="game", ref="p1"))
        peer = dict(hinted=dict(cause="game", ref="p2"))
        flags = checks(self.source, own, peer)
        self.assertTrue(any("разные фразы" in f for f in flags))
        self.assertTrue(any("Вместо расхождения" in f for f in flags))

    def test_plan_and_recovery(self):
        scenes = {"a": self.lines}
        jobs = night.review_plan(scenes, self.terms)
        self.assertEqual(len(jobs), 10)
        self.assertNotEqual(jobs, night.review_plan(scenes, {}))
        calls = []

        def chat(prompt, body, schema):
            calls.append(body)
            return {k: v.get("enum", ["<x>"])[0] for k, v in schema["properties"].items()}

        with TemporaryDirectory() as tmp, patch("app.night.verify_device"), \
                patch("app.night.awake", return_value=nullcontext()), \
                patch("app.night.monitor", return_value=nullcontext(Mock())), \
                patch("app.night.managed", return_value=nullcontext(chat)), \
                patch("app.night.Session.check"), patch("app.night.Session.wait"):
            folder = Path(tmp)
            args = dict(folder=folder, scenes=scenes, minutes=1, smoke=False, terms=self.terms)
            self.assertEqual(night.run(**args)["ok"], 10)
            self.assertEqual(night.run(**args)["reused"], 10)
            self.assertEqual(len(calls), 10)
            self.assertEqual([i for i, b in enumerate(calls) if "roles" in b], [3, 8])
            self.assertNotIn("<x>", render(folder, scenes, self.terms))
            self.assertEqual(json.loads((folder / "report.json").read_bytes())["state"], "complete")
