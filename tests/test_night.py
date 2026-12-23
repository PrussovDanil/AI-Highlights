import json
import unittest
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from app import night
from app.night_runtime import Halt, Session, awake
from app.resources import ResourceError, Sample


class NightTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.scenes = {"a": [dict(channel="microphone", text="private words", at=0)]}
        self.good = dict(goal="?", result="?", action="?", missed="?")
        self.ac = self.enterContext(patch("app.night_runtime.on_ac", return_value=True))

    def fake(self, chat):
        self.enterContext(patch("app.night.verify_device"))
        self.enterContext(patch("app.night.awake", return_value=nullcontext()))
        self.enterContext(patch("app.night.monitor", return_value=nullcontext(Mock())))
        self.enterContext(patch("app.night.managed", return_value=nullcontext(chat)))
        self.enterContext(patch.object(Session, "wait"))

    def test_resume_skips_saved_and_fails_on_change(self):
        chat = Mock(side_effect=[self.good, ResourceError("private words"), self.good])
        self.fake(chat)
        first = night.run(self.folder, self.scenes, 1, True)
        self.assertEqual((first["state"], first["ok"]), ("resource_stop", 1))
        second = night.run(self.folder, self.scenes, 1, True)
        self.assertEqual((second["state"], second["reused"]), ("complete", 1))
        old, = (self.folder / "history").glob("*.json")
        self.assertEqual(json.loads(old.read_bytes())["state"], "resource_stop")
        self.assertEqual(night.run(self.folder, self.scenes, 1, True)["reused"], 2)
        self.scenes["a"][0]["text"] = "changed"
        self.assertEqual(night.run(self.folder, self.scenes, 1, True)["state"], "checkpoint_mismatch")
        self.assertEqual(chat.call_count, 3)
        self.assertNotIn("private", (self.folder / "report.json").read_text())

    def test_invalid_answer_does_not_stop_batch(self):
        chat = Mock(side_effect=[{}, self.good])
        self.fake(chat)
        result = night.run(self.folder, self.scenes, 1, True)
        self.assertEqual((result["state"], result["invalid"]), ("complete_with_invalid", 1))

    def test_stop_limit_power_and_emergency(self):
        session = Session(self.folder, 1)
        self.ac.return_value = False
        with self.assertRaisesRegex(Halt, "no_ac"):
            session.check()
        self.ac.return_value = True
        with self.assertRaisesRegex(Halt, "emergency"):
            session.observe(Sample(85, 55, 10, 4000, 4000, 6000), "pause")
        self.assertEqual(session.reason, "emergency")
        session.deadline = 0
        with self.assertRaisesRegex(Halt, "time_limit"):
            session.check()
        (self.folder / "STOP").touch()
        self.assertEqual(night.run(self.folder, self.scenes, 1, True)["state"], "manual_stop")

    def test_power_state_restored_on_failure(self):
        with patch("app.night_runtime.ctypes.windll", create=True) as lib:
            with self.assertRaises(KeyboardInterrupt), awake():
                raise KeyboardInterrupt
            calls = lib.kernel32.SetThreadExecutionState.call_args_list
            self.assertEqual([c.args[0] for c in calls], [0x80000001, 0x80000000])

    def test_stop_while_waiting(self):
        session = Session(self.folder, 1)
        session.last = Sample(66, 56, 0, 4000, 4000, 6000)
        with patch("app.night_runtime.time.sleep",
                   side_effect=lambda _: (self.folder / "STOP").touch()):
            with self.assertRaisesRegex(Halt, "manual_stop"):
                session.wait(Mock(), 0)

    def test_input_and_plan(self):
        scenes = self.scenes | {"b": self.scenes["a"]}
        self.assertEqual(len(night.plan(scenes, True)), 2)
        self.assertEqual([x[0] for x in night.plan(scenes, False)], list("44448888"))
        for bad in ({}, {"../escape": self.scenes["a"]}):
            with self.assertRaises(ValueError):
                night.plan(bad, False)
        with self.assertRaises(ValueError):
            Session(self.folder, 0)

    def test_removed_scene_blocks_partial_resume(self):
        self.ac.return_value = False
        scenes = self.scenes | {"b": self.scenes["a"]}
        self.assertEqual(night.run(self.folder, scenes, 1, False)["state"], "no_ac")
        self.assertEqual(night.run(self.folder, self.scenes, 1, False)["state"], "checkpoint_mismatch")
