import itertools
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from app.credentials import load_credentials
from app.settings import ConfigError, Laughter, load_settings

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = (ROOT / "config.example.yaml").read_text(encoding="utf-8")
CANARY = "private-test-value-9345"


class ConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.config = self.folder / "config.yaml"
        self.env = self.folder / ".env"
        self.log = self.folder / "logs/app.jsonl"
        self.config.write_text(EXAMPLE, encoding="utf-8")

    def check_cli(self, code: int) -> None:
        env = dict(os.environ, PYTHONPATH=str(ROOT), OPENAI_API_KEY=CANARY)
        for name in ("GEMINI_API_KEY", "TELEGRAM_BOT_TOKEN"):
            env.pop(name, None)
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-m", "app.check_config"],
            cwd=self.folder, env=env, capture_output=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn(CANARY, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if self.log.exists():
            self.assertNotIn(CANARY, self.log.read_text(encoding="utf-8"))

    @patch("app.settings.os.cpu_count", return_value=12)
    def test_all_track_assignments(self, _count) -> None:
        data = yaml.safe_load(EXAMPLE)
        for numbers in itertools.permutations(range(1, 5)):
            data["tracks"] = dict(zip(data["tracks"], numbers, strict=True))
            self.config.write_text(yaml.safe_dump(data), encoding="utf-8")
            tracks = load_settings(self.config).tracks
            self.assertEqual((tracks.microphone, tracks.discord, tracks.game, tracks.other), numbers)

    def test_bad_config(self) -> None:
        for old, new in [
            ("footage", "''"), ("footage", "Master/footage"), ("footage", "42"),
            ("other: 4", "other: 1"), ("other: 4", "other: 5"),
            ("microphone: 1", "microphone: true"), ("game: 3", "game: '3'"),
            ("game: 3", "game: 3\n  game: 3"), ("discord: 2", ""),
            ("threads: 2", "threads: 0"), ("threads: 2", "threads: true"),
            ("gpu_index: 0", "gpu_index: -1"), ("cuda", "cpu"),
            ("gpu_index: 0", "gpu_index: 1:05"), ("threads: 2", "threads: 010"),
            ("threads: 2", "threads: !!int '_1'"),
            ("large-v3-turbo", CANARY), ("INFO", "verbose"), ("tracks:", CANARY + ":"),
        ]:
            with self.subTest(old=old, new=new), self.assertRaises(ConfigError):
                self.config.write_text(EXAMPLE.replace(old, new), encoding="utf-8")
                load_settings(self.config)

    def test_bin_and_legacy_config(self) -> None:
        for replacement, expected in [("", "footage"), ("source_bin: Игры", "Игры")]:
            text = EXAMPLE.replace("source_bin: footage", replacement)
            self.config.write_text(text, encoding="utf-8")
            self.assertEqual(load_settings(self.config).source_bin, expected)

    def test_laughter_thresholds(self) -> None:
        data = yaml.safe_load(EXAMPLE)
        self.assertEqual(load_settings(self.config).laughter, Laughter(0.05, 0.10))
        del data["laughter"]
        self.config.write_text(yaml.safe_dump(data), encoding="utf-8")
        self.assertEqual(load_settings(self.config).laughter, Laughter(0.05, 0.10))
        data["laughter"] = {"candidate": 0.25, "confident": 1}
        self.config.write_text(yaml.safe_dump(data), encoding="utf-8")
        thresholds = load_settings(self.config).laughter
        self.assertEqual(thresholds, Laughter(0.25, 1.0))
        self.assertIsInstance(thresholds.confident, float)

    def test_bad_laughter_thresholds(self) -> None:
        data = yaml.safe_load(EXAMPLE)
        del data["laughter"]
        prefix = yaml.safe_dump(data) + "laughter: "
        for raw in (
            "null", "{}", "{candidate: 0.05}", "{confident: 0.1}",
            "{candidate: 0, confident: 1}", "{candidate: -0.1, confident: 1}",
            "{candidate: 0.1, confident: 0.1}", "{candidate: 0.2, confident: 0.1}",
            "{candidate: 0.1, confident: 1.1}", "{candidate: .nan, confident: 0.2}",
            "{candidate: 0.1, confident: .inf}", "{candidate: 0.1, confident: true}",
            "{candidate: '0.05', confident: 1}", "{candidate: 0.1, confident: 0:00.5}",
            "{candidate: 0.1, confident: 1, confident: 0.5}",
            "{candidate: 0.1, confident: 1, token: " + CANARY + "}",
        ):
            with self.subTest(raw=raw):
                self.config.write_text(prefix + raw, encoding="utf-8")
                with self.assertRaises(ConfigError) as error:
                    load_settings(self.config)
                self.assertNotIn(CANARY, str(error.exception))

    def test_cpu_mode(self) -> None:
        self.assertEqual(load_settings(self.config).runtime.model, "large-v3-turbo")
        cpu = EXAMPLE.replace("cuda", "cpu").replace("float16", "int8")
        self.config.write_text(cpu, encoding="utf-8-sig")
        self.assertEqual(load_settings(self.config).runtime.compute_type, "int8")

    @patch.dict(os.environ, {"OPENAI_API_KEY": CANARY}, clear=True)
    def test_credentials(self) -> None:
        self.assertIsNone(load_credentials(self.env).gemini)
        self.env.write_text("OPENAI_API_KEY=ignored\nGEMINI_API_KEY=a=b", encoding="utf-8")
        keys = load_credentials(self.env)
        self.assertEqual(keys.openai, CANARY)
        self.assertEqual(keys.gemini, "a=b")
        self.assertNotIn(CANARY, repr(keys))

    def test_safe_events(self) -> None:
        self.check_cli(0)
        self.env.write_text(f"UNKNOWN={CANARY}", encoding="utf-8")
        self.check_cli(1)
        self.config.write_text(f"tracks: [{CANARY}", encoding="utf-8")
        self.check_cli(1)
        self.config.unlink()
        self.check_cli(1)
        rows = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([row["event"] for row in rows], ["config.valid"] + ["config.invalid"] * 3)
        for row in rows:
            self.assertEqual(set(row), {"timestamp", "level", "event"})

    def test_log_threshold_and_failure(self) -> None:
        self.config.write_text(EXAMPLE.replace("INFO", "ERROR"), encoding="utf-8")
        self.check_cli(0)
        self.assertFalse(self.log.exists())
        self.config.write_text(EXAMPLE, encoding="utf-8")
        self.log.parent.touch()
        self.check_cli(2)
