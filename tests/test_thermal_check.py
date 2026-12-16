import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.resources import Guard, ResourceError, Sample
from app.thermal_check import measurement_log, windows
from app.thermal_report import render


class ThermalTests(unittest.TestCase):
    def test_copy_only_bounds(self):
        data = dict(manifest_sha256="a", start=5, end=605,
                    shortlist=[dict(start=6, end=80, picks=[dict(comment="private")])])
        self.assertEqual(windows(data, "a"), [dict(start=6, end=80)])
        for change in (dict(start=-1), dict(end=606), dict(manifest_sha256="b"),
                       dict(shortlist=[]), dict(shortlist=[dict(start=1, end=7)]),
                       dict(shortlist=[dict(start=50, end=171)])):
            with self.assertRaises(ValueError):
                windows(data | change, "a")

    def test_observer(self):
        s = Sample(52, 40, 3, 2000, 6000, 50000)
        values = []
        guard = Guard(lambda: s, lambda value, mode: values.append((value, mode)))
        guard.poll()
        self.assertEqual(values, [(s, "ready")])
        with patch.object(guard, "observe", side_effect=OSError()):
            guard.poll()
        self.assertIsNotNone(guard.error)

    def test_interrupted_report(self):
        for reason in (KeyboardInterrupt(), ResourceError("stop")):
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as folder:
                src = Path(folder) / "samples.jsonl"
                with self.assertRaises(type(reason)) as caught, measurement_log(src) as log:
                    json.dump(dict(cpu_c=85, gpu_c=44, gpu_percent=4, ram_free_mib=4000,
                                   vram_free_mib=4050, stage="Whisper", t=0, state="pause"), log)
                    raise reason
                self.assertIs(caught.exception, reason)
                page = src.with_suffix(".html").read_text(encoding="utf8")
                self.assertIn("Проверка прервана", page)
                self.assertEqual(page.count("<circle "), 2)

    def test_bad_log_preserves_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "samples.jsonl"
            with self.assertRaisesRegex(ResourceError, "stop"), measurement_log(src) as log:
                log.write("{")
                raise ResourceError("stop")
            self.assertFalse(src.with_suffix(".html").exists())

    def test_graph(self):
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "samples.jsonl"
            row = dict(cpu_c=50, gpu_c=44, gpu_percent=4, ram_free_mib=4000,
                       vram_free_mib=4050, stage="<model>", t=0, state="ready")
            src.write_text(json.dumps(row))
            page = render(src).read_text(encoding="utf8")
            self.assertIn("&lt;model&gt;", page)
            self.assertNotIn("Проверка прервана", page)
            self.assertEqual(page.count("<circle "), 2)
            self.assertNotIn("min-width:700px", page)
            self.assertNotIn("div{", page)
            self.assertEqual(page.count('<div class="panel">'), 2)
            self.assertIn("#thermal-report>.panel{", page)
            self.assertIn('type="range" min="0" max="0"', page)
            self.assertIn("chart.onpointerdown", page)
            self.assertNotIn("<model>", page)
            with self.assertRaises(FileExistsError):
                render(src)
