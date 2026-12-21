import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from app.deadlock_hud import respawn
from app.video_motion import FRAMES, HEIGHT, WIDTH
from app.visual_cause import attach
from app.visual_review import analyze


def frames(indices, full=False):
    plain = bytes(WIDTH*HEIGHT*3)
    panel = bytearray(plain)
    for y in range(155 if full else 159, 174 if full else 169):
        start = (y*WIDTH+162)*3
        panel[start:start+126] = bytes([205, 45, 50])*42
    return b"".join(panel if i in indices else plain for i in range(FRAMES))


class RespawnTest(unittest.TestCase):
    def test_health_then_death_and_laugh(self):
        raw = bytearray(frames(range(17, 24)))
        for i in range(8, 16):
            for y in range(42):
                x = 84+y//3
                pos = ((i*HEIGHT+138+y)*WIDTH+x)*3
                width = 13 if y == 0 else 2
                raw[pos:pos+width*3] = bytes([200, 60, 30])*width
        lines = [dict(role="discord", start=1, end=1.8, text="Беги!"),
                 dict(role="microphone", start=4.6, end=14, text="Меня убили"),
                 dict(role="game", start=1, end=2, text="Отходи"),
                 dict(role="discord", start=1, end=2, text="Отходи", review=["timing"])]
        v = attach(dict(onset=4.5), ["unknown"]*2, 0, game="deadlock",
                   rgb=bytes(raw), lines=lines)["visual"]
        health, death = v["event_links"]
        self.assertEqual((health["event"], health["at"]), ("low_health", 2))
        self.assertEqual([c["relation"] for c in health["cues"]], ["warning"])
        self.assertEqual(death["event"], "death")
        self.assertTrue(death["within_one_frame"])
        self.assertTrue(death["cues"][-1]["extended"])
        self.assertIsNone(v["comment_at"])
        self.assertFalse(v["cause_confirmed"])

    def test_timing_uncertainty(self):
        lines = [dict(role="discord", start=1, end=4, text="Уходи"),
                 dict(role="microphone", start=12, end=13, text="Я умер")]
        for i in (0, 12, 20):
            v = attach(dict(onset=4), ["unknown"]*2, 0, game="deadlock",
                       rgb=frames(range(i, 24)), lines=lines)["visual"]
            if i == 12:
                self.assertEqual([c["relation"] for c in v["event_links"][0]["cues"]],
                                 ["overlap"])
            else:
                self.assertEqual(v["event_links"], [])

    def test_source_times_and_exclusive_output(self):
        scenes = [dict(start=100, end=end, laugh_context=[dict(cause=dict(onset=105))])
                  for end in (105.5, 110)]
        with TemporaryDirectory() as tmp:
            source, output = Path(tmp)/"clip.mp4", Path(tmp)/"out.jsonl"
            source.touch()
            check = Mock()

            def extract(path, start, target):
                self.assertEqual((path, start), (source, 100.5))
                target.write_bytes(frames(range(14, 24)))

            with patch("app.visual_review.extract", extract):
                analyze(source, scenes, output, "deadlock", check, None)
                with self.assertRaises(FileExistsError):
                    analyze(source, scenes, output, "deadlock", check, None)
            check.assert_called_once()
            short, valid = map(json.loads, output.read_bytes().splitlines())
            self.assertEqual(short["skip"], "short_window")
            self.assertFalse(valid["model_used"])
            self.assertEqual(valid["evidence"]["visual"]["respawn"]["at"], 104)

    def test_persistent_panel_and_timing(self):
        for i, state in [(0, "already_visible"), (1, "already_visible"),
                         (16, "before"), (18, "after"), (19, "after")]:
            with self.subTest(i=i):
                panel = respawn(frames(range(i, 24)), 10, 14.5)
                self.assertEqual(panel["state"], state)
                self.assertEqual(panel["at"], None if i < 2 else 10+i/4)

    def test_flash_and_red_screen(self):
        for rgb in (frames([3, 4]), frames(range(24), True)):
            self.assertEqual(respawn(rgb, 0, 3)["state"], "not_detected")
        with self.assertRaises(ValueError):
            respawn(b"", 0, 3)
        with self.assertRaises(ValueError):
            respawn(frames([]), 0, 6)

    def test_profile_and_comment(self):
        raw = frames(range(12, 24))
        line = dict(role="microphone", start=5, end=6, text="Меня убили")
        cause = dict(onset=4)
        self.assertNotIn("respawn", attach(cause, ["attack"]*2, 0, rgb=raw)["visual"])
        result = attach(cause, ["death"]*2, 0, game="deadlock", rgb=raw, lines=[line])
        self.assertEqual(result["visual"]["lead_seconds"], 1)
        self.assertFalse(result["visual"]["within_one_frame"])
        close = attach(cause, ["unknown"]*2, 0, game="deadlock", rgb=frames(range(15, 24)))
        self.assertTrue(close["visual"]["within_one_frame"])
        self.assertEqual(result["visual"]["comment_at"], 5)
        self.assertTrue(result["visual"]["corroborated"])
        self.assertFalse(result["visual"]["cause_confirmed"])
        self.assertNotIn("visual", cause)
        for other in [dict(line, review=True), dict(line, role="game"), dict(line, end=19)]:
            v = attach(cause, ["death", "attack"], 0, game="deadlock",
                       rgb=raw, lines=[other])["visual"]
            self.assertIsNone(v["comment_at"])
            self.assertFalse(v["corroborated"])
            self.assertTrue(v["death_candidate"])
