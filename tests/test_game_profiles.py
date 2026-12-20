import json
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

from app.game_profiles import BUILTINS, GENERAL, resolve
from app.settings import ConfigError, load_settings
from app.speech import DEFAULT_HINTS, vocabulary
from app.video_events import run, situation


class GameTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.cfg = self.folder / "config.yaml"
        text = (Path(__file__).parents[1] / "config.example.yaml").read_text("utf8")
        self.old = "\n".join(s for s in text.splitlines() if not s.startswith("game_profile:"))
        self.cfg.write_text(self.old, encoding="utf8")

    def test_legacy_and_override(self):
        self.assertEqual(load_settings(self.cfg).game, GENERAL)
        self.assertEqual(vocabulary(extra=GENERAL.terms), DEFAULT_HINTS)
        for name, profile in BUILTINS.items():
            self.assertEqual(load_settings(self.cfg, game=name).game, profile)
        self.assertNotIn("Лэш", vocabulary(extra=BUILTINS["cs2"].terms))
        self.assertNotIn("крипер", vocabulary(extra=BUILTINS["deadlock"].terms))

    def test_primary_games(self):
        for label, key, word in [("Helldivers 2", "helldivers2", "стратагема"),
                                 ("Rainbow Six Siege", "r6siege", "дефьюзер"),
                                 ("R6 Siege", "r6siege", "брич"),
                                 ("Deadlock", "deadlock", "Лэш")]:
            profile = load_settings(self.cfg, game=label).game
            self.assertEqual(profile.name, key)
            self.assertIn(word, vocabulary(extra=profile.terms))

    def test_two_stage(self):
        self.assertEqual(situation("A or B"), "unknown")
        self.assertEqual(situation("E."), "death")
        (self.folder / "inputs.json").write_text('[{"id": 7}, {"id": 8}]')
        answers = iter(["B", "A", "C"])

        def worker(*args):
            return dict(answer=next(answers), choice="?")

        with patch("app.video_events.monitor", return_value=nullcontext(lambda: None)), \
                patch("app.video_events.managed", return_value=nullcontext(worker)), \
                patch("app.video_events.time.sleep"):
            run(self.folder, Path("unused"), profile=BUILTINS["deadlock"], two_stage=True)
        rows = (self.folder / "game-deadlock-staged.jsonl").read_text().splitlines()
        travel, combat = map(json.loads, rows)
        self.assertFalse(travel["checked"])
        self.assertIsNone(travel["answer"])
        self.assertEqual(combat["situation"], "combat")
        self.assertEqual(combat["answer"], "C")

    def test_custom_and_personal_vocabulary(self):
        self.cfg.write_text(self.old + "\ngame_profile: racing\ngame_profiles:\n"
                            "  racing:\n    terms: [дрифт]\n    events: [spin, jump, crash]\n",
                            encoding="utf8")
        game = load_settings(self.cfg).game
        path = self.folder / "words.txt"
        path.write_text("ДРИФТ\nгонка", encoding="utf8")
        hints = vocabulary(path, extra=game.terms)
        self.assertEqual(hints.casefold().count("дрифт"), 1)
        self.assertIn("гонка", hints)
        self.assertEqual(load_settings(self.cfg, game="general").game, GENERAL)

    def test_reject_invalid(self):
        with self.assertRaises(ConfigError):
            load_settings(self.cfg, game="../unknown")
        for events in ([], ["a", "A", "b"], ["a", "b", "<|video_pad|>"]):
            with self.assertRaises(ValueError):
                resolve("test", {"test": {"terms": [], "events": events}})

    def test_video_without_reference_labels(self):
        (self.folder / "inputs.json").write_text('[{"id": 7}, {"id": 8}]')
        answers = iter(["B", "D"])

        def worker(path, reverse, prompt, limit):
            self.assertIn("creeper", prompt)
            return dict(answer=next(answers), choice="?")

        with patch("app.video_events.monitor", return_value=nullcontext(lambda: None)), \
                patch("app.video_events.managed", return_value=nullcontext(worker)), \
                patch("app.video_events.time.sleep"):
            run(self.folder, Path("unused"), profile=BUILTINS["minecraft"])
        rows = (self.folder / "game-minecraft.jsonl").read_text().splitlines()
        self.assertIn("lava", json.loads(rows[0])["hypothesis"])
        self.assertEqual(json.loads(rows[1])["hypothesis"], "unknown")
        self.assertNotIn("expected", json.loads(rows[0]))
