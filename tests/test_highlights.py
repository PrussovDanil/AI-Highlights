import hashlib
import json
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path

from app.highlights import MODEL, RATE, ReportError, check_reports, ratings
from app.settings import Laughter


class HighlightTests(unittest.TestCase):
    def test_require_same_clock_and_thresholds(self):
        speech = dict(manifest_sha256="a", start=10, seconds=60, sample_rate=RATE)
        sounds = dict(speech, laughter=asdict(Laughter()), model_sha256=MODEL)
        self.assertEqual(check_reports(speech, sounds, "a", Laughter()), (10, 60))
        for change in (dict(start=11), dict(manifest_sha256="b"), dict(seconds=59),
                       dict(sample_rate=8000), dict(laughter=None)):
            with self.subTest(change=change), self.assertRaises(ReportError):
                check_reports(speech, sounds | change, "a", Laughter())

    def test_feedback_exact_peak_and_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "feedback.json"
            event = dict(role="discord", peak=1.5, category="laughter")
            source = dict(manifest_sha256="a", model_sha256=MODEL, events=[event])
            raw = json.dumps(source).encode()
            path.with_name("events.json").write_bytes(raw)
            row = dict(role="discord", peak=1.5, event_index=0, confirmed=False)
            data = dict(manifest_sha256="a", events_sha256=hashlib.sha256(raw).hexdigest(),
                        labels=[row])
            path.write_text(json.dumps(data))
            self.assertEqual(ratings([path, path], "a"), {("discord", "laughter", 1.5): "rejected"})
            for change in (dict(peak=1.6), dict(role="microphone"), dict(event_index=-1)):
                path.write_text(json.dumps(data | dict(labels=[row | change])))
                with self.assertRaises(ReportError):
                    ratings([path], "a")
            path.write_text(json.dumps(data | dict(events_sha256="wrong")))
            with self.assertRaises(ReportError):
                ratings([path], "a")
