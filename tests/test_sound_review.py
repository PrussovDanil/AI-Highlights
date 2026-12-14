import base64
import io
import re
import tempfile
import unittest
import wave
from collections import Counter
from fractions import Fraction
from pathlib import Path

from app.audio import RATE
from app.sound_review import CATEGORIES, ROLES, _select, write_review

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "NumPy required")
class SoundReviewTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.audio = np.zeros(RATE * 20, dtype=np.float32)
        self.windows = {role: (Fraction(601, 2), self.audio) for role in ROLES}
        self.event = dict(
            role="discord", obs=4, category="laughter", label="Laugh <script>", score=0.75,
            start=303.0, end=304.0, peak=303.5,
        )

    def render(self, event: dict) -> tuple[str, bytes]:
        text = write_review(self.folder, [event], self.windows).read_text(encoding="utf-8")
        data = re.findall(r'src="data:audio/wav;base64,([^"]+)"', text)
        self.assertEqual(len(data), 1)
        with wave.open(io.BytesIO(base64.b64decode(data[0], validate=True))) as wav:
            self.assertEqual(wav.getparams()[:3], (1, 2, RATE))
            return text, wav.readframes(wav.getnframes())

    def test_offline_escaped_and_aligned(self) -> None:
        self.audio[3 * RATE] = -1
        text, pcm = self.render(self.event)
        self.assertIn("A4 · Discord", text)
        self.assertIn("00:05:03.500", text)
        self.assertIn("00:05:01.500 — 00:05:05.500", text)
        self.assertIn("Laugh &lt;script&gt;", text)
        self.assertNotIn("<script", text)
        self.assertNotIn("https:", text)
        self.assertEqual(len(pcm), 4 * RATE * 2)
        self.assertEqual(np.frombuffer(pcm, "<i2")[2 * RATE], -32768)
        with self.assertRaises(FileExistsError):
            write_review(self.folder, [], {})

    def test_long_preview_around_peak(self) -> None:
        text, pcm = self.render(dict(self.event, start=301, end=320, peak=312))
        self.assertEqual(len(pcm), 10 * RATE * 2)
        self.assertIn("00:05:07.000 — 00:05:17.000", text)

    def test_clip_to_available_audio(self) -> None:
        _, pcm = self.render(dict(self.event, start=300.5, peak=301, end=301.5))
        self.assertEqual(len(pcm), 5 * RATE)

    def test_limits_and_role_balance(self) -> None:
        events = [
            dict(self.event, category=category, role=role, score=score / 10)
            for role in ROLES for category in CATEGORIES for score in range(10)
        ]
        selected = _select(events, self.windows)
        self.assertEqual(len(selected), 36)
        self.assertEqual(Counter(e["role"] for e in selected), {role: 12 for role in ROLES})
        self.assertEqual(set(e["category"] for e in selected), set(CATEGORIES))
        only_one = _select(events[:10], self.windows)
        self.assertEqual([e["score"] for e in only_one], [0.9, 0.8, 0.7, 0.6, 0.5, 0.4])

    def test_empty_review(self) -> None:
        page = write_review(self.folder, [], {}).read_text(encoding="utf-8")
        self.assertNotIn("<audio", page)
        self.assertIn("0 из 0", page)
