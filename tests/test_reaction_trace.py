import unittest

from app.reaction_trace import reaction_trace


class TraceTest(unittest.TestCase):
    events = [dict(role="discord", category="laughter", tier="confident", peak=12)]
    lines = [dict(start=t, end=t+1, role="discord", text=txt) for t, txt in
             [(1, "А если так?"), (4, "Ответ на вопрос"), (6, "Ха-ха-ха!"), (9, "Еще одна фраза")]]

    def test_transcribed_laughter_precedes_peak(self):
        r = reaction_trace(self.lines, self.events, 0, 15, 9)
        self.assertEqual((r["onset"], r["status"]), (6, "during_or_after"))
        self.assertEqual(r["candidate"], self.lines[1])
        self.assertEqual(r["setup"], self.lines[0])

    def test_uncertain_and_boundary(self):
        for e in [dict(self.events[0], tier="candidate"), dict(self.events[0], peak=15)]:
            self.assertEqual(reaction_trace(self.lines, [e], 0, 15, 1)["status"], "unconfirmed")

    def test_no_context(self):
        r = reaction_trace(self.lines[:1], self.events, 0, 15, 1)
        self.assertEqual(r["status"], "before")
        self.assertIsNone(r["candidate"])
        with self.assertRaises(ValueError):
            reaction_trace([], [], 2, 1, None)
