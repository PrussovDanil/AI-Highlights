import json
import unittest
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from app import night
from app.night_runtime import Halt, Session, awake
from app.resources import ResourceError, ResourceLimit, Sample, state


class NightTests(unittest.TestCase):
    def test_day_and_night_timing(self):
        from app.night_runtime import review_pacing
        self.assertEqual(review_pacing("4", "day"), (5, False))
        self.assertEqual(review_pacing("8", "day"), (5, True))
        self.assertEqual(review_pacing("4", "night"), (15, False))
        self.assertEqual(review_pacing("8", "night"), (10, False))
        with self.assertRaises(ValueError):
            review_pacing("8", "other")

    def test_adaptive_8b_rest(self):
        from app.night_runtime import adaptive_rest
        for cpu, gpu, expected in [(54, 47, 2), (55, 47, 3), (54, 48, 3),
                                   (56, 49, 3), (57, 47, 5), (53, 50, 5)]:
            self.assertEqual(adaptive_rest(Sample(cpu, gpu, 0, 4000, 6000, 6000)), expected)

    def test_adaptive_wait_respects_reheating_and_extra_rest(self):
        session = Session(self.folder, 1)
        session.model = "8"
        session.last = Sample(54, 47, 0, 4000, 6000, 6000)
        session.cool_until = 6
        session.deadline = 20
        with patch("app.night_runtime.time") as clock:
            clock.monotonic.return_value = 0
            def tick(_):
                clock.monotonic.return_value += 1
                cpu = 60 if clock.monotonic.return_value < 7 else 56
                session.last = Sample(cpu, 47, 0, 4000, 6000, 6000)
            clock.sleep.side_effect = tick
            session.wait(Mock(), 5, adaptive=True)
            self.assertEqual(clock.sleep.call_count, 7)

    def test_memory_retry_keeps_finished_job(self):
        low = Sample(55, 44, 0, 4000, 1100, 6000)
        chat = Mock(side_effect=[self.good, ResourceLimit("low_ram", low), self.good])
        self.fake(chat)
        with patch.object(Session, "wait_memory") as wait:
            result = night.run(self.folder, self.scenes, 1, True)
        wait.assert_called_once()
        self.assertEqual((result["ok"], result["memory_waits"], result["ram_min_mib"]), (2, 1, 1100))
        self.assertEqual(chat.call_count, 3)

    def test_whisper_gate_does_not_lower_unload_or_qwen_limits(self):
        session = Session(self.folder, 1)
        session.model = "asr"
        self.assertEqual(session.required_ram_mib, 4096)
        with self.assertRaisesRegex(ResourceLimit, "low_ram"):
            session.watch_model(Sample(50, 44, 0, 4000, 1535, 6000), "ready")
        for model in ("4", "8", "visual", "", "unknown"):
            session.model = model
            self.assertEqual(session.required_ram_mib, 5120)

    def test_memory_recovery_stability_and_stop(self):
        session = Session(self.folder, 1)
        low = Sample(55, 44, 0, 4000, 800, 6000)
        high = Sample(55, 44, 0, 4000, 6000, 6000)
        clock = Mock()
        clock.monotonic.return_value = 0
        clock.sleep.side_effect = lambda _: setattr(clock.monotonic, "return_value",
                                                   clock.monotonic.return_value + 15)
        clock.time.return_value = 0
        session.deadline = 120
        with patch("app.night_runtime.sample", side_effect=[high, low, high, high, high]) as read, \
                patch("app.night_runtime.time", clock):
            session.wait_memory()
            self.assertEqual(read.call_count, 5)
        (self.folder / "STOP").touch()
        with self.assertRaisesRegex(Halt, "manual_stop"):
            session.wait_memory()

    def test_memory_thermal_and_limits(self):
        session = Session(self.folder, 1)
        with self.assertRaisesRegex(ResourceLimit, "low_ram"):
            session.watch_model(Sample(50, 44, 0, 4000, 1400, 6000), "ready")
        with patch("app.night_runtime.time.sleep"), patch("app.night_runtime.sample",
                return_value=Sample(78, 44, 0, 4000, 800, 6000)):
            with self.assertRaisesRegex(Halt, "thermal_stop"):
                session.wait_memory()
        for vram, disk, code in [(100, 6000, "low_vram"), (4000, 100, "low_disk")]:
            with self.assertRaisesRegex(ResourceLimit, code):
                state(Sample(50, 44, 0, vram, 800, disk))

    def test_large_model_requires_cooler_sample(self):
        session = Session(self.folder, 1)
        session.model = "8"
        session.last = Sample(59, 50, 0, 4000, 4000, 6000)
        def cool(_):
            session.last = Sample(58, 50, 0, 4000, 4000, 6000)
        with patch("app.night_runtime.time.sleep", side_effect=cool) as delay:
            session.wait(Mock(), 0)
            delay.assert_called_once()

    def test_early_thermal_stop_and_cooling(self):
        session = Session(self.folder, 5)
        session.observe(Sample(75, 55, 10, 4000, 4000, 6000), "slow")
        self.assertGreater(session.cool_until, 0)
        for cpu, gpu in [(78, 50), (60, 69)]:
            with self.assertRaisesRegex(Halt, "thermal_stop"):
                session.observe(Sample(cpu, gpu, 10, 4000, 4000, 6000), "slow")

    def test_nvidia_second_and_memory_settings(self):
        import os
        with patch.dict(os.environ), patch("app.night.verify_device", side_effect=["1", "0"]), \
                patch("app.night.model", return_value=nullcontext("chat")):
            with night.night_worker("8", False) as chat:
                self.assertEqual(chat, "chat")
                self.assertEqual(os.environ["GGML_VK_VISIBLE_DEVICES"], "1")
                self.assertEqual(os.environ["LLAMA_ARG_CACHE_RAM"], "0")

    def test_never_load_after_wrong_mapping(self):
        import os
        with patch.dict(os.environ), patch("app.night.verify_device", return_value="1"), \
                self.assertRaisesRegex(Halt, "device"):
            with night.night_worker("8", True):
                self.fail("Wrong GPU")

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

    def test_display_request_only_during_opt_in_batch(self):
        with patch("app.night_runtime.ctypes.windll", create=True) as lib:
            change = lib.kernel32.SetThreadExecutionState
            with self.assertRaises(KeyboardInterrupt), awake(keep_display=True):
                change.assert_called_once_with(0x80000003)
                raise KeyboardInterrupt
            change.assert_called_with(0x80000000)
            change.return_value = 0
            with self.assertRaisesRegex(Halt, "sleep_guard"), awake(keep_display=True):
                self.fail("failed display request must block startup")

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
