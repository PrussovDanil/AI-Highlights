import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from app.probe import ProbeError, probe
from app.settings import Tracks


class ProbeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.source = Path(__file__)
        self.tracks = Tracks(microphone=3, discord=1, game=4, other=2)
        self.video = dict(
            index=0, codec_type="video", codec_name="h264", width=1920, height=1080,
            avg_frame_rate="60000/1001", r_frame_rate="60000/1001",
            time_base="1/90000", start_pts=9000, duration_ts=90000,
        )
        self.audio = [
            dict(index=n, codec_type="audio", codec_name="aac", sample_rate="48000",
                 channels=2, time_base="1/48000", start_pts=4800, duration_ts=48000)
            for n in (1, 3, 4, 6)
        ]
        self.data = {
            "format": {"format_name": "mov,mp4", "duration": "1.100000", "filename": "private"},
            "streams": [
                *reversed(self.audio), self.video, {"index": 2, "codec_type": "data"},
                {"index": 5, "codec_type": "video", "disposition": {"attached_pic": 1}},
            ],
        }
        runner = patch("app.probe.subprocess.run")
        self.run = runner.start()
        self.addCleanup(runner.stop)

    def read(self) -> dict:
        self.run.return_value.stdout = json.dumps(self.data).encode()
        return probe(self.source, self.tracks)

    def test_roles_follow_audio_order_not_global_index(self) -> None:
        report = self.read()
        self.assertEqual(report["video"]["avg_frame_rate"], "60000/1001")
        self.assertEqual(
            [(s["obs"], s["index"], s["role"]) for s in report["audio"]],
            [(1, 1, "discord"), (2, 3, "other"), (3, 4, "microphone"), (4, 6, "game")],
        )
        self.assertNotIn("private", json.dumps(report))
        self.assertEqual(self.run.call_args.args[0][-1], str(self.source.absolute()))
        self.assertEqual(self.run.call_args.kwargs["timeout"], 60)

    def test_distinct_start_and_end_offsets(self) -> None:
        self.audio[0].update(start_pts=-480, duration_ts=54000)
        self.audio[1].update(start_pts=4801, duration_ts=47999)
        a, b, c, d = self.read()["audio"]
        self.assertEqual(a["duration_seconds"], "9/8")
        self.assertEqual((a["start_offset_ms"], a["end_offset_ms"]), (-110, 15))
        self.assertAlmostEqual(b["start_offset_ms"], 1 / 48)
        self.assertEqual(b["end_offset_ms"], 0)
        for stream in (c, d):
            self.assertEqual((stream["start_offset_ms"], stream["end_offset_ms"]), (0, 0))

    def test_invalid_stream_count(self) -> None:
        self.data["streams"].remove(self.audio[0])
        with self.assertRaisesRegex(ProbeError, "аудиопотока"):
            self.read()
        self.data["streams"].append(dict(self.video, index=7))
        with self.assertRaisesRegex(ProbeError, "видеопоток"):
            self.read()

    def test_bad_or_missing_fields(self) -> None:
        for key, bad in [
            ("time_base", "1/0"), ("sample_rate", "0"), ("codec_name", ""),
            ("start_pts", None), ("channels", True), ("duration_ts", 0), ("index", 0),
        ]:
            with self.subTest(key=key), patch.dict(self.audio[0], {key: bad}):
                with self.assertRaises(ProbeError):
                    self.read()
        del self.video["start_pts"]
        with self.assertRaises(ProbeError):
            self.read()

    def test_missing_file(self) -> None:
        with self.assertRaises(ProbeError):
            probe(self.source.parent, self.tracks)
        self.run.assert_not_called()

    def test_invalid_json(self) -> None:
        self.run.return_value.stdout = b"private"
        with self.assertRaises(ProbeError) as error:
            probe(self.source, self.tracks)
        self.assertNotIn("private", str(error.exception))

    def test_subprocess_failures(self) -> None:
        for problem in [
            FileNotFoundError("private"), subprocess.TimeoutExpired("private", 60),
            subprocess.CalledProcessError(1, "private", stderr=b"private"),
        ]:
            self.run.side_effect = problem
            with self.subTest(problem=problem), self.assertRaises(ProbeError) as error:
                probe(self.source, self.tracks)
            self.assertNotIn("private", str(error.exception))
