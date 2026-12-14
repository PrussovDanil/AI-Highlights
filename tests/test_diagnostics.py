import io
import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from app import diagnostics as diag


class DiagnosticsTest(unittest.TestCase):
    def test_multiple_devices(self) -> None:
        data = "GPU A, 610, 8192, 4096, 42\nGPU B, 610, 2048, 0, [N/A]"
        with patch.object(diag, "run", return_value=data):
            result = diag.gpu()
        self.assertIn("4096 из 8192", result)
        self.assertIn("42 °C", result)
        self.assertIn("GPU B", result)
        self.assertIn("н/д", result)

    def test_bad_gpu_data(self) -> None:
        for value in ("", "partial", "GPU, 610, 1024, 2048, 45"):
            with self.subTest(value=value), patch.object(diag, "run", return_value=value):
                with self.assertRaises(ValueError):
                    diag.gpu()

    def test_wrong_tool(self) -> None:
        with patch.object(diag, "run", return_value="ffprobe version 9.1"):
            with self.assertRaises(ValueError):
                diag.version("ffmpeg")

    @patch.object(diag, "cpu", return_value="CPU")
    @patch.object(diag, "ram", return_value="RAM")
    def test_independent_failures(self, _ram, _cpu) -> None:
        errors = [
            FileNotFoundError(),
            subprocess.TimeoutExpired("ffmpeg", 10),
            subprocess.CalledProcessError(3, "ffprobe"),
        ]
        with patch.object(diag, "run", side_effect=errors):
            report = diag.collect(Path.cwd())
        self.assertIn("не найден", report["GPU"]["error"])
        self.assertIn("ожидания", report["FFmpeg"]["error"])
        self.assertIn("3", report["FFprobe"]["error"])
        self.assertIn("value", report["Disk"])

    @patch("sys.platform", "win32")
    @patch("sys.argv", ["diagnostics", "--json"])
    def test_json_exit_codes(self) -> None:
        for field, code in (("value", 0), ("error", 1)):
            report = {"CPU": {field: "проверка"}}
            with patch.object(diag, "collect", return_value=report):
                with patch("sys.stdout", new_callable=io.StringIO) as output:
                    self.assertEqual(diag.main(), code)
                    self.assertEqual(json.loads(output.getvalue()), report)
