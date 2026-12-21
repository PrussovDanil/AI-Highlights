import unittest

from app.recording_context import moment_clock, obs_clock, recording_context


class RecordingTests(unittest.TestCase):
    def test_clock(self):
        uid = "local:2026-07-01 23-38-01.mp4"
        ctx = recording_context(dict(uid=uid), purpose="досъёмка", party="с друзьями")
        self.assertEqual(ctx["local_start"], "23:38:01")
        self.assertEqual(moment_clock(ctx, 1319.6), "00:00:00")
        self.assertEqual(moment_clock(ctx, 86400), "23:38:01")
        self.assertEqual(ctx["party"], "с друзьями")
        self.assertEqual(ctx["purpose"], "досъёмка")
        self.assertEqual(obs_clock("folder/2026-07-01 23-38-01.mkv"), "23:38:01")

    def test_optional(self):
        self.assertIsNone(obs_clock("2026-02-30 01-23-45.mp4"))
        ctx = recording_context({"uid": "local:renamed.mp4"})
        self.assertTrue(all(v is None for v in ctx.values()))
        self.assertIsNone(moment_clock(ctx, 3))
        manual = recording_context({"local_start": "22:45:12"}, clock="09:30:00")
        self.assertEqual(moment_clock(manual, 5), "09:30:05")
        for kw in [dict(party="unknown"), dict(purpose="test"), dict(clock="25:00:00")]:
            with self.assertRaises(ValueError):
                recording_context({}, **kw)
