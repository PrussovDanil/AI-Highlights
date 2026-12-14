import json
import tempfile
import unittest
import wave
from fractions import Fraction
from pathlib import Path

from app.settings import Tracks
from app.speech_input import SpeechInputError, load_window

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "NumPy required")
class SpeechInputTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.manifest = Path(temp.name) / "manifest.json"
        self.tracks = Tracks(2, 1, 3, 4)
        self.signal = np.arange(-16000, 16000, dtype="<i2")
        self.rows = []
        for role, obs, shift in [("discord", 1, -1), ("microphone", 2, 1)]:
            chunks = []
            for index, left in enumerate((0, 12500)):
                right = 12500 if not index else len(self.signal)
                name = f"{role}-{index:05d}.wav"
                with wave.open(str(self.manifest.parent / name), "wb") as out:
                    out.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                    out.writeframes((shift * self.signal[left:right]).tobytes())
                chunks.append({
                    "file": name, "start_sample": left, "samples": right - left,
                    "start_seconds": str(Fraction(shift + 3 * left, 48000)),
                    "end_seconds": str(Fraction(shift + 3 * right, 48000)),
                })
            self.rows.append({
                "role": role, "obs": obs, "time_base": "1/48000", "start_pts": 48000 + shift,
                "duration_seconds": "2", "chunks": chunks,
            })
        self.data = {
            "video": {"start_pts": 90, "time_base": "1/90"},
            "format": "pcm_s16le", "sample_rate": 16000, "channels": 1, "tracks": self.rows,
        }

    def read(self, start: int = 0) -> dict:
        self.manifest.write_text(json.dumps(self.data), encoding="utf-8")
        return load_window(self.manifest, self.tracks, start, 1)

    def test_join_and_fractional_offsets(self) -> None:
        first, second = self.read(), self.read(1)
        for role, shift, skip in [("microphone", 1, 0), ("discord", -1, 1)]:
            time, audio = first[role]
            self.assertEqual(time, Fraction(shift + skip * 3, 48000))
            self.assertEqual(audio.dtype, np.float32)
            self.assertEqual(len(audio), 16000)
            self.assertEqual(second[role][0], time + 1)
            np.testing.assert_array_equal(audio, self.signal[skip:skip + 16000] * shift / 32768)
        self.assertEqual(len(second["discord"][1]), 15999)
        self.assertEqual(len(second["microphone"][1]), 16000)
        self.assertEqual(len(self.read(2)["microphone"][1]), 0)
        self.assertEqual(len(self.read(2)["discord"][1]), 0)

    def test_wrong_role_or_missing_track(self) -> None:
        self.rows[0]["obs"] = 2
        with self.assertRaises(SpeechInputError):
            self.read()
        self.rows.pop(0)
        with self.assertRaises(SpeechInputError):
            self.read()

    def test_game_is_opt_in_and_other_is_never_loaded(self) -> None:
        self.read()
        with self.assertRaises(SpeechInputError):
            load_window(self.manifest, self.tracks, 0, 1, include_game=True)
        game = json.loads(json.dumps(self.rows[0]).replace("discord", "game"))
        game["obs"] = 3
        for original, target in zip(self.rows[0]["chunks"], game["chunks"], strict=True):
            (self.manifest.parent / target["file"]).write_bytes(
                (self.manifest.parent / original["file"]).read_bytes()
            )
        self.rows.extend([game, {"role": "other", "obs": 4}])
        self.assertEqual(set(self.read()), {"microphone", "discord"})
        windows = load_window(self.manifest, self.tracks, 0, 1, include_game=True)
        self.assertEqual(set(windows), {"microphone", "discord", "game"})

    def test_reject_modified_chunk(self) -> None:
        chunk = self.rows[0]["chunks"][1]
        for key, value in [
            ("file", "../private.wav"), ("file", "microphone-00001.wav"),
            ("start_sample", 12501), ("end_seconds", "2"), ("samples", True),
        ]:
            previous = chunk[key]
            chunk[key] = value
            with self.subTest(key=key), self.assertRaises(SpeechInputError) as error:
                self.read()
            self.assertNotIn("private", str(error.exception))
            chunk[key] = previous

    def test_truncated_file(self) -> None:
        wav = self.manifest.parent / self.rows[0]["chunks"][0]["file"]
        wav.write_bytes(wav.read_bytes()[:-10])
        with self.assertRaises(SpeechInputError):
            self.read()
