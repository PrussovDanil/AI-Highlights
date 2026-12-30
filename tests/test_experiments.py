import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest import TestCase
from unittest.mock import Mock, patch

from app import checked, experiments, notify_menu, notify_preview, review_offer
from app.notify_review import Review
from app.recording_cache import atomic_json, signature


class UniversalTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.active = self.root/"private"/"active.json"
        self.enterContext(patch.object(experiments, "RUNS", self.root/"runs"))
        self.enterContext(patch.object(experiments, "CONFIG", self.root/"config"))
        self.enterContext(patch.object(checked, "LAUNCH", self.root/"latest.json"))
        self.cfg = dict(title="Сравнение", root="compare", question="Что лучше?",
                        options=["Вариант А", "Вариант Б", "Одинаково"])
        self.module = "workspace.example"
        self.config = experiments.CONFIG/"example.json"
        self.api = Mock()
        self.api.call.return_value = {"message_id": 12}
        self.review = Review(self.api, 1, 2, self.active)

    def test_dynamic_choices_frozen_on_launch(self):
        self.assertIsNone(experiments.definition(self.module))
        atomic_json(self.config, self.cfg)
        start = time.time_ns()-10**9
        checked.record_launch(self.module, start)
        atomic_json(self.config, dict(self.cfg, title="Другой", options=["Нет", "Да"]))
        rows = [dict(start=1, end=2)]
        key = signature(rows)[:20]
        folder = self.root/"compare"/key
        atomic_json(folder/"plan.json", rows)
        (folder/"01.mp4").write_bytes(b"fixture")
        (folder/"review.html").touch()
        original = review_offer.prepare
        with patch.object(review_offer, "Path", side_effect=lambda name:self.root), patch.object(
                review_offer, "prepare", side_effect=lambda *a, **kw:original(*a, **kw, active=self.active)):
            button = review_offer.offer(self.module, start, 1, 2)
        self.assertIn("reply_markup", button)
        self.assertIn("Сравнение", notify_menu.catalog(self.active.parent, 1, 2)["reply_markup"]["inline_keyboard"][0][0]["text"])
        self.assertNotIn("reply_markup", notify_menu.catalog(self.active.parent, 7, 2))
        self.api.video.return_value = {"message_id": 10}
        query = {"from": {"id": 1, "is_bot": False}, "message": {"chat": {"id": 1, "type": "private"}},
                 "data": "review:"+key, "id": "q"}
        with patch("app.notify_review.collection", return_value=folder):
            self.review.handle({"callback_query": query}, False)
        caption, markup = self.api.video.call_args.args[2:]
        self.assertIn(self.cfg["question"], caption)
        self.assertEqual([r[0]["text"] for r in markup["inline_keyboard"][:3]], self.cfg["options"])
        self.review.handle({"message": {"message_id": 11, "text": "2"}}, True)
        self.assertEqual(self.review.load()["answers"][0]["answer"], "2")
        self.assertNotIn("reply_markup", notify_menu.catalog(self.active.parent, 1, 2))
        experiments.finish(self.module, start, 0, 15)
        self.assertIn("готово", notify_menu.history(self.active.parent, 1, 2))
        self.assertIn("Завершено", notify_preview.preview_reply("status"))

    def test_status_and_estimate(self):
        self.assertFalse(notify_preview.eta(1, 10, 15))
        self.assertFalse(notify_preview.eta(10, 10, 100))
        atomic_json(self.root/"progress.json", dict(done=2, total=10))
        self.assertIn("Осталось примерно 4 мин", notify_preview.counters(self.root, time.time()-60, "status"))

    def test_validation_and_quiet_mode(self):
        for change in [dict(root="../secrets"), dict(options=["а", "А"]), dict(title=""),
                       dict(options=["one"]), dict(options=["ok", "bad\nlabel"])]:
            with self.assertRaises(ValueError):
                experiments.validate(dict(self.cfg, **change))
        atomic_json(self.config, self.cfg)
        with patch.object(checked.subprocess, "run", return_value=Mock(returncode=0)), patch.object(
                checked, "notify") as notify:
            checked.main([self.module, "plan"])
            notify.assert_not_called()
            checked.main([self.module, "run"])
            notify.assert_called_once()
            self.assertEqual(notify.call_args.args[0], "Сравнение")
            self.assertEqual(json.loads(checked.LAUNCH.read_bytes())["spec"], self.cfg)
