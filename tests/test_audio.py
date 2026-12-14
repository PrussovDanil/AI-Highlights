import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import chdir
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from app.audio import AudioError, command, extract, read_chunks, select_source, verify_pcm
from app.probe import probe
from app.settings import Tracks, load_settings

ROOT = Path(__file__).resolve().parents[1]


class AudioTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = {
            "uid": "id", "path": str(self.root / "source.mp4"),
            "metadata": {"audio": [
                {"index": n, "role": role, "duration_seconds": "2"}
                for n, role in enumerate(("game", "other", "discord", "microphone"), 2)
            ]},
        }

    def test_excludes_other_by_role(self) -> None:
        cmd = command(self.source, self.root, 1, 2)
        self.assertEqual([cmd[i+1] for i, arg in enumerate(cmd) if arg == "-map"],
                         ["0:2", "0:4", "0:5"])
        self.assertIn("-n", cmd)
        self.assertNotIn("-y", cmd)

    def test_report_guard(self) -> None:
        settings = load_settings(ROOT / "config.example.yaml")
        report = self.root / "report.json"
        report.write_text(json.dumps({"source_bin": "footage", "sources": [self.source]}))
        with patch("app.audio.probe", return_value={}) as check:
            for index in (0, -1, 2):
                with self.assertRaises(AudioError):
                    select_source(report, index, settings)
            check.assert_not_called()
            with self.assertRaisesRegex(AudioError, "Метаданные"):
                select_source(report, 1, settings)

    def test_disk_guard(self) -> None:
        with chdir(self.root), patch("app.audio.shutil.disk_usage") as usage:
            usage.return_value.free = 1024
            with self.assertRaisesRegex(AudioError, "места"):
                extract(self.source, 1, 2)
            self.assertFalse(list(Path("workspace").iterdir()))

    def test_report_keeps_probe_types_and_rejects_network_paths(self) -> None:
        settings = load_settings(ROOT / "config.example.yaml")
        report = self.root / "test.json"
        self.source["metadata"] = {"index": True}
        data = {"source_bin": "footage", "sources": [self.source]}
        report.write_text(json.dumps(data))
        with patch("app.audio.probe", return_value={"index": 1}) as check:
            source = select_source(report, 1, settings)
            self.assertIs(type(source["metadata"]["index"]), int)
            self.source["path"] = r"\\server\share\clip.mp4"
            report.write_text(json.dumps(data))
            with self.assertRaises(AudioError):
                select_source(report, 1, settings)
            check.assert_called_once()

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_real_aac_joins_and_tampering(self) -> None:
        args = ["ffmpeg", "-v", "error", "-nostdin", "-n",
                "-f", "lavfi", "-i", "color=size=64x64:rate=60"]
        for freq in (300, 440, 560, 710):
            args.extend(["-f", "lavfi", "-i", f"sine=f={freq}:r=48000"])
        for index in range(5):
            args.extend(["-map", str(index)])
        args.extend(["-t", "2.375", "-c:v", "mpeg4", "-ac", "2", "-c:a", "aac",
                     self.source["path"]])
        subprocess.run(args, check=True, timeout=20)
        self.source["metadata"] = probe(Path(self.source["path"]), Tracks(4, 3, 1, 2))
        with chdir(self.root):
            manifest = extract(self.source, 1, 2, verify=True).absolute()
        tracks = json.loads(manifest.read_text(encoding="utf-8"))["tracks"]
        self.assertEqual([t["obs"] for t in tracks], [1, 3, 4])
        self.assertEqual(len({t["verified_sha256"] for t in tracks}), 3)
        for track in tracks:
            chunks = track["chunks"]
            self.assertEqual([c["samples"] for c in chunks], [16000, 16000, 6000])
            self.assertEqual(chunks[0]["end_seconds"], chunks[1]["start_seconds"])
            self.assertEqual(chunks[-1]["end_seconds"], "19/8")
        shifted = read_chunks(manifest.parent, tracks[0], 1, Fraction(1, 4))
        self.assertEqual(shifted[0]["start_seconds"], "-1/4")
        path = manifest.parent / tracks[0]["chunks"][1]["file"]
        raw = bytearray(path.read_bytes())
        raw[-1] ^= 1
        path.write_bytes(raw)
        with self.assertRaisesRegex(AudioError, "PCM"):
            verify_pcm(self.source, manifest.parent, tracks, 2)
