import unittest
from unittest.mock import Mock

from app.temporal_cause import assess
from app.video_motion import prepare


class TemporalTests(unittest.TestCase):
    def setUp(self):
        self.lines = [dict(at=-1, channel="discord", text="ой", comment="hidden")]
        self.audio = dict(events=[], loudest_dbfs=[], label="hidden")

    def test_same_inputs_except_video(self):
        chat = Mock(return_value=dict(goal="?", outcome="?", why="?", cause="unknown"))
        for desc in (None, "START: dark; MIDDLE: bright; END: menu"):
            assess(chat, self.lines, self.audio, desc)
        a, b = [call.args for call in chat.call_args_list]
        self.assertEqual(a[0], b[0])
        self.assertEqual(a[2], b[2])
        self.assertNotIn("hidden", str(a))
        self.assertNotIn("video", a[1])
        self.assertEqual(a[1] | {"video": desc}, b[1])

    def test_invalid_description(self):
        for desc in (" ", "x" * 1501):
            with self.assertRaises(ValueError):
                assess(Mock(), self.lines, self.audio, desc)

    def test_video_length_matches_frame_rate(self):
        raw = bytes(24 * 384 * 216 * 3)
        for fps in (8, 0, 4.0, 6):
            with self.assertRaises(ValueError):
                prepare(None, "qwen", raw, False, "test", fps)
        with self.assertRaises(ValueError):
            prepare(None, "qwen", raw * 2, False, "test", 4)
