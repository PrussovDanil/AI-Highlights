import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from app import checked, experiments, notify_bot as bot
from app.notify_state import render, snapshot, transition


class Notifications(unittest.TestCase):
    def test_preview_does_not_mix_old_monitor_or_old_samples(self):
        from app.recording_cache import atomic_json, signature
        rows = [{"n": 1}, {"n": 2}]
        key = signature(rows)[:20]
        folder = self.root/key
        with patch.object(checked, "LAUNCH", self.root/"launch.json"), patch(
                "app.review_offer.ROOTS", {"workspace.emotion20": str(self.root.resolve())}), patch.object(
                    bot, "current", side_effect=AssertionError("old monitor")):
            atomic_json(checked.LAUNCH, dict(module="workspace.emotion20", started=100, selection=key))
            atomic_json(self.root/"old"/"plan.json", [])
            self.assertIn("Нет данных", bot.reply("status", self.root))
            atomic_json(folder/"plan.json", rows)
            (folder/"01.mp4").touch()
            samples = folder/"samples.jsonl"
            samples.write_text(json.dumps(dict(t=99, cpu_c=90)))
            text = bot.reply("status", self.root)
            self.assertIn("Эмоциональные реакции", text)
            self.assertIn("1/2", text)
            self.assertNotIn("90 °C", text)
            self.assertNotIn("готова", text)
            samples.write_text(json.dumps(dict(t=101, cpu_c=55, gpu_c=40, ram_free_mib=4000)))
            self.assertIn("55 °C", bot.reply("temperature", self.root))
            self.assertIn("4000", bot.reply("memory", self.root))
            (folder/"02.mp4").touch()
            self.assertNotIn("готова", bot.reply("progress", self.root))
            (folder/"review.html").touch()
            self.assertIn("готова", bot.reply("progress", self.root))

    def test_launch_in_status_only(self):
        from datetime import datetime
        stamp = datetime(2026, 1, 8, 13, 2, 3)
        with patch.object(checked, "LAUNCH", self.root/"launch.json"):
            checked.record_launch("workspace.dialogue20", int(stamp.timestamp()) * 10**9)
            self.assertIn("08.01.2026 13:02:03", bot.reply("status", self.root))
            self.assertNotIn("08.01.2026", bot.reply("progress", self.root))
            checked.LAUNCH.write_text("invalid")
            self.assertNotIn("Последний запуск", bot.reply("status", self.root))

    def test_legacy_plan_time(self):
        with patch.object(checked, "LAUNCH", self.root/"missing"), patch(
                "app.review_offer.ROOTS", {"workspace.gap20": str(self.root.resolve())}):
            sub = self.root/"one"
            sub.mkdir()
            (sub/"plan.json").touch()
            self.assertIn("По времени записи плана", bot.reply("status", self.root))

    def test_progress_timestamp_is_not_start(self):
        progress = self.root/"progress.json"
        for t in (110, 120):
            progress.write_text(json.dumps(dict(stage="1/9", done=1, total=5, t=t)))
            (self.root/"samples.jsonl").write_text(json.dumps(dict(t=t, state="ready", run_started=100)))
            self.assertEqual(snapshot(self.root, 121)["run_started"], 100)

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(experiments, "RUNS", self.root/"runs"))
        self.message = {"from": {"id": 12345, "is_bot": False},
                        "chat": {"id": 12345, "type": "private"}, "text": "/status"}

    def test_only_owner_in_private_chat(self):
        for command in (*bot.BUTTONS.values(), "start"):
            self.assertEqual(bot.command(dict(self.message, text="/"+command), 12345), command)
        for button, cmd in bot.BUTTONS.items():
            self.assertEqual(bot.command(dict(self.message, text=button), 12345), cmd)
        self.assertIsNone(bot.command(self.message, 999))
        for change in [{"chat": {"id": 12345, "type": "group"}}, {"forward_origin": {}},
                       {"chat": {"id": 42, "type": "private"}}, {"text": "/stop now"},
                       {"text": "/start pair"}, {"from": {"is_bot": True, "id": 12345}}]:
            self.assertIsNone(bot.command({**self.message, **change}, 12345))

    def test_binding_single_use(self):
        self.enterContext(patch.object(bot, "PAIR", self.root / "pair"))
        self.enterContext(patch.object(bot, "OWNER", self.root / "owner"))
        self.enterContext(patch.object(bot, "protect", side_effect=lambda data: data))
        bot.PAIR.write_text(json.dumps(dict(code="sample", expires=9999999999)))
        api = Mock()
        update = dict(update_id=7, message=dict(self.message, text="/start sample"))
        api.call.side_effect = [[update], [update], {"id": 99}]
        with self.assertRaises(ValueError):
            bot.bind(api, "0000")
        bot.bind(api, "2345")
        self.assertFalse(bot.PAIR.exists())
        self.assertEqual(json.loads(bot.OWNER.read_bytes())["owner"], 12345)
        with self.assertRaises(ValueError):
            bot.bind(api, "2345")

    def test_delay_recovery_and_completion(self):
        for mode, delay in [("ram", 600), ("cool", 300), ("stale", 180), ("stall", 900)]:
            s = dict(mode=mode, since=1)
            state = dict(sent="start")
            self.assertFalse(transition(s, state, delay)[0])
            alert, state = transition(s, state, delay+1)
            self.assertEqual(alert, mode)
            self.assertFalse(transition(s, state, delay+15)[0])
            self.assertEqual(transition(dict(mode="active"), state, delay+20)[0], "resume")
        for end in ("manual", "ready", "stopped"):
            alert, state = transition(dict(mode=end), {}, 0)
            self.assertEqual(alert, end)
            self.assertFalse(transition(dict(mode=end), state, 1)[0])

    def test_progress_and_cooling(self):
        (self.root/"progress.json").write_text(json.dumps(dict(stage="5/9 secret", done=1, total=8, t=1)))
        samples = [dict(t=i, state="waiting_ram", ram_free_mib=4300, cpu_c=51, gpu_c=41)
                   for i in range(1, 604, 2)]
        (self.root/"samples.jsonl").write_text("\n".join(map(json.dumps, samples))+"\n{")
        data = snapshot(self.root, 604)
        self.assertEqual(transition(data, {}, 604)[0], "ram")
        self.assertIn("820", render(data, 604))
        self.assertNotIn("secret", render(data, 604))
        (self.root/"cooling.jsonl").write_text(json.dumps(dict(t=607, state="slow", cpu=71, gpu=56)))
        self.assertEqual(snapshot(self.root, 609)["mode"], "cool")
        self.assertEqual(snapshot(self.root, 1000)["mode"], "stale")
        (self.root/"STOP").touch()
        self.assertEqual(snapshot(self.root, 1000)["mode"], "stopped")
        (self.root/"ready.json").touch()
        self.assertEqual(snapshot(self.root, 1000)["mode"], "ready")
