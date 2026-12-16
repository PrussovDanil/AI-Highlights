import unittest
from fractions import Fraction
from pathlib import Path

from app.sounds import HOP, INPUT, SoundError, candidates, frames, init_model
from app.settings import Laughter, Runtime

try:
    import numpy as np
    import onnxruntime
except ImportError:
    np = None


class ThreadTests(unittest.TestCase):
    def test_yamnet_limit_is_specific_to_gentle(self) -> None:
        for profile, expected in (("gentle", 1), ("standard", 2)):
            runtime = Runtime(2, "cuda", 0, "float16", "large-v3-turbo", profile)
            self.assertEqual(runtime.yamnet_threads, expected)
            self.assertEqual(runtime.cpu_threads, 2)


@unittest.skipIf(np is None, "Optional sound dependencies")
class SoundTests(unittest.TestCase):
    def test_only_laughter_uses_two_thresholds(self) -> None:
        scores = np.zeros((6, 521))
        scores[:, 13] = [.049, .05, .099, 0, .07, .10]
        scores[:, 39] = .15
        scores[:, 420] = .15
        args = (1, Fraction(0), 60000, .2, Laughter(.05, .10))
        names = [str(i) for i in range(521)]
        voice = candidates(scores, names, "microphone", *args)
        self.assertEqual([e["tier"] for e in voice], ["candidate", "confident"])
        self.assertEqual(voice[0]["start"], .48)
        self.assertEqual(candidates(scores, names, "game", *args), [])

    def test_separate_roles_and_clock(self) -> None:
        scores = np.zeros((4, 521))
        scores[:, 420] = 0.9
        scores[:, 13] = [0.2, 0.8, 0.1, 0.7]
        args = (2, Fraction(1201, 2), 32000, 0.2)
        labels = [str(i) for i in range(521)]
        voice = candidates(scores, labels, "discord", *args)
        self.assertEqual([e["category"] for e in voice], ["laughter", "laughter"])
        self.assertEqual(voice[0]["start"], 600.5)
        self.assertAlmostEqual(voice[0]["peak"], 601.46)
        self.assertEqual(voice[1]["end"], 602.5)
        game = candidates(scores, labels, "game", *args)
        self.assertEqual([e["category"] for e in game], ["explosion"])

    def test_extra_padding_frame_is_not_duplicated(self) -> None:
        class Session:
            def run(self, outputs, data):
                n = len(data["waveform"])
                rows = 1 + (n - INPUT) // HOP
                return [np.zeros((rows + 1, 521))]

        audio = np.zeros(INPUT + HOP * 50, dtype=np.float32)
        self.assertEqual(frames(Session(), audio).shape, (51, 521))

    def test_bad_model_output(self) -> None:
        class Broken:
            def run(self, outputs, data):
                return [np.full((1, 521), np.nan)]

        with self.assertRaises(SoundError):
            frames(Broken(), np.zeros(16000))

    @unittest.skipUnless(Path("models/yamnet/yamnet.onnx").is_file(), "No local weights")
    def test_real_silence_tone_and_batch_boundary(self) -> None:
        session, names = init_model(2)
        silence = frames(session, np.zeros(16000, dtype=np.float32))
        self.assertEqual(names[silence[0].argmax()], "Silence")
        tone = np.sin(2 * np.pi * 1000 * np.arange(48000) / 16000).astype("f")
        self.assertEqual(names[frames(session, tone)[0].argmax()], "Beep, bleep")
        audio = np.random.default_rng(1).normal(0, .1, 64 * 16000).astype("f")
        whole = session.run(["output_0"], {"waveform": audio})[0]
        np.testing.assert_allclose(frames(session, audio), whole, atol=1e-5)
