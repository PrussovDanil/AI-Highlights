import unittest

from app.sequence_policy import evaluate


def windows(*times):
    result = []
    for i in range(8):
        start = 9.5+4*i
        abilities = [dict(at=t, slot=1) for t in times if start <= t < start+6]
        result.append(dict(start=start, end=start+6, abilities=abilities,
                           team_kills=[], event_links=[]))
    return result


class PolicyTest(unittest.TestCase):
    def test_direct_keeps_earlier_steps_separate(self):
        result = evaluate(40, windows(10, 25, 30, 38))
        self.assertEqual(result["decision"], "direct")
        self.assertEqual([s["at"] for s in result["steps"]], [30, 38])
        self.assertEqual([s["at"] for s in result["context"]], [10, 25])
        self.assertFalse(result["cause_confirmed"])

    def test_context_alone_never_triggers_selection(self):
        result = evaluate(40, windows(10, 19.75, 38))
        self.assertEqual(result["decision"], "insufficient_events")
        self.assertFalse(result["context"])

    def test_support_must_match_added_event(self):
        tiles = windows(12, 20, 36)
        self.assertEqual(evaluate(40, tiles)["decision"], "needs_speech")
        line = dict(role="microphone", start=21, end=23, text="Я перепутал кнопки")
        result = evaluate(40, tiles, [line])
        self.assertEqual(result["decision"], "supported")
        self.assertEqual(result["support"][0]["at"], 20)
        self.assertEqual(result["context"][0]["at"], 12)
        for lines in ([], [dict(line, review=["timing"])], [dict(line, role="discord")],
                      [dict(line, start=37, end=38)], [dict(line, start=26, end=27)],
                      [dict(line, text="Я не перепутал кнопки")]):
            self.assertEqual(evaluate(40, tiles, lines)["decision"], "no_support")

    def test_loss_comment_and_ambiguous_overlap(self):
        tiles = windows(37)
        tiles[4]["event_links"].append(dict(at=27, event="death"))
        line = dict(role="microphone", start=28, end=29, text="Меня убили")
        self.assertEqual(evaluate(40, tiles, [line])["decision"], "supported")
        self.assertEqual(evaluate(40, tiles, [dict(line, start=26)])["decision"], "no_support")
