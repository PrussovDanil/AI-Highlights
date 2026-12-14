import json
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

from app.media import inspect_bin, save_report
from app.probe import ProbeError
from app.resolve_inventory import Clip, Inventory, InventoryError
from app.settings import load_settings


def clip(uid: str, codec: str = "h264", available: bool = True) -> Clip:
    return Clip(uid, "Master/footage", uid, uid, "Media", "60", "", available, codec, "")


class MediaTests(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = load_settings(Path(__file__).resolve().parents[1] / "config.example.yaml")

    @patch("app.media.snapshot")
    @patch("app.media.probe")
    def test_partial_report(self, probe, snapshot) -> None:
        snapshot.return_value = Inventory("test", 1, [
            clip("audio", ""), clip("offline", available=False), clip("broken"), clip("ok"),
        ])
        probe.side_effect = [ProbeError("invalid streams"), {"video": {}}]
        result = inspect_bin(self.settings)
        snapshot.assert_called_once_with("footage")
        self.assertEqual(probe.call_count, 2)
        probe.assert_called_with(Path("ok"), self.settings.tracks)
        offline, broken, ok = result["sources"]
        self.assertIn("error", offline)
        self.assertEqual(broken["error"], "invalid streams")
        self.assertIn("metadata", ok)

    @patch("app.media.snapshot", return_value=Inventory("test", 1, []))
    def test_empty_bin(self, snapshot) -> None:
        with self.assertRaises(InventoryError):
            inspect_bin(self.settings)
        snapshot.assert_called_once_with("footage")

    def test_local_report(self) -> None:
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            path = save_report('{"project":"Проверка"}')
            self.assertEqual(path.parent, Path("workspace"))
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["project"], "Проверка")
