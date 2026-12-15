import base64
import io
import re
import tempfile
import unittest
import wave
from fractions import Fraction
from pathlib import Path

from app.audio import RATE
from app.scene_review import write_review

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "NumPy required")
class SceneReviewTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.scene = {
            "start": 3.5, "end": 4.5, "peak": 4, "score": 67,
            "reasons": ["<test>"], "doubts": ["проверьте & уточните"],
            "segments": [
                {"role": "discord", "text": "Вторая", "start": 4, "end": 4.3, "review": []},
                {"role": "microphone", "text": "</div><script>bad()</script>", "start": 3.75,
                 "end": 4.2, "review": ["timing"]},
            ],
        }

    def test_stereo_alignment_and_local_page(self) -> None:
        impulse = np.zeros(RATE, dtype=np.float32)
        impulse[0] = 1
        windows = {
            "microphone": (Fraction(7, 2), impulse),
            "discord": (Fraction(15, 4), impulse),
            "game": (Fraction(4), impulse),
            "other": (Fraction(17, 4), impulse),
        }
        page = write_review(self.folder, [self.scene], windows).read_text(encoding="utf-8")
        payload = re.findall('src="data:audio/wav;base64,([^"]+)"', page)
        self.assertEqual(len(payload), 1)
        with wave.open(io.BytesIO(base64.b64decode(payload[0], validate=True))) as wav:
            self.assertEqual(wav.getparams()[:4], (2, 2, RATE, RATE))
            data = np.frombuffer(wav.readframes(RATE), "<i2").reshape(-1, 2)
        self.assertGreater(data[0, 0], data[0, 1])
        self.assertGreater(data[RATE // 4, 1], data[RATE // 4, 0])
        self.assertEqual(data[RATE // 2, 0], data[RATE // 2, 1])
        self.assertLess(data[RATE // 2, 0], data[0, 1])
        self.assertEqual(np.count_nonzero(data), 6)
        self.assertIn("00:00:03.500 — 00:00:04.500", page)
        self.assertLess(page.index("bad()"), page.index("Вторая"))
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("&lt;test&gt;", page)
        self.assertIn("проверьте &amp; уточните", page)
        self.assertEqual(page.count("<script>"), 1)
        self.assertNotIn("https:", page)
        self.assertEqual(page.count('aria-pressed="false"'), 10)
        self.assertIn("Скопировать оценки", page)

    def test_ranking_limit(self) -> None:
        scenes = [dict(self.scene, score=i, segments=[]) for i in range(12)]
        page = write_review(self.folder, scenes, {}).read_text(encoding="utf-8")
        self.assertEqual(page.count("<article "), 10)
        self.assertNotIn("<strong>1.0 / 100", page)
        self.assertLess(page.index("11.0 / 100"), page.index("2.0 / 100"))

    def test_no_candidates_and_no_overwrite(self) -> None:
        path = write_review(self.folder, [], {})
        self.assertNotIn("<audio", path.read_text(encoding="utf-8"))
        with self.assertRaises(FileExistsError):
            write_review(self.folder, [self.scene], {})
