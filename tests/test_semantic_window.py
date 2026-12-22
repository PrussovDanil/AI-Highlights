import unittest

from app.semantic_window import (consensus, isolated_pairs, judge, pair_verdict,
                                 prepare, reconsider, window_verdict)


def sample():
    tiles = []
    for i in range(8):
        a = 9.5+4*i
        tiles.append(dict(start=a, end=a+6, team_kills=[], event_links=[],
                          abilities=[dict(at=t, slot=1) for t in [24, 36] if a <= t < a+6]))
    return tiles


class SemanticWindowTest(unittest.TestCase):
    def test_isolated_only_eligible_and_reversed(self):
        payload = prepare(40, sample(), [self.line, dict(self.line, start=31, end=32)])
        pair, = isolated_pairs(payload)
        seen = []
        def chat(prompt, body, schema):
            seen.append(next(iter(body)))
            self.assertEqual(body["pairs"], ["E1-L1"])
            return dict(pair="E1-L1", verdict="direct", reason="ok")
        first, second = [judge(chat, pair, reverse=r) for r in (False, True)]
        self.assertEqual(seen, ["events", "lines"])
        self.assertEqual(pair_verdict(first, second), "direct")
        self.assertEqual(pair_verdict(first, dict(second, verdict="plausible")), "unstable")
        self.assertEqual(window_verdict(["none", "direct", "direct"]), "direct")
        self.assertEqual(window_verdict([]), "no_pair")

    def setUp(self):
        self.line = dict(start=25, end=26, role="microphone", text="Я промазал")

    def test_blind_input_and_word_boundaries(self):
        lines = [self.line, dict(self.line, review=["timing"]), dict(self.line, role="game"),
                 dict(self.line, start=39, end=42, words=[
                     dict(word="до", start=39, end=40), dict(word="после", start=40, end=41)])]
        payload = prepare(40, sample(), lines)
        self.assertEqual(set(payload), {"events", "lines"})
        self.assertEqual([s["text"] for s in payload["lines"]], ["Я промазал", "до"])
        self.assertEqual([e["target"] for e in payload["events"]], [True, False])

    def test_counterbalanced_stable_pair(self):
        calls = []
        def chat(prompt, payload, schema):
            calls.append(payload["events"][0]["id"])
            return dict(pair="E1-L1", verdict="direct", reason="Совпадение")
        r = reconsider(chat, 40, sample(), [self.line])
        self.assertEqual(calls, [1, 2])
        self.assertTrue(r["accepted"])
        self.assertEqual(r["link"]["event_at"], 24)
        self.assertFalse(r["cause_confirmed"])
        self.assertEqual(reconsider(chat, 40, sample(), [])["verdict"], "none")
        self.assertEqual(len(calls), 2)

    def test_reject_invalid_pair_and_unstable_claim(self):
        vote = dict(event=1, line=1, verdict="direct", reason="OK")
        for key in ("E2-L1", "E1-L7", "none"):
            bad = dict(pair=key, verdict="direct", reason="OK")
            self.assertEqual(reconsider(lambda *_: bad, 40, sample(), [self.line])["verdict"],
                             "invalid")
        far = dict(self.line, start=34, end=35)
        self.assertFalse(reconsider(lambda *_: vote, 40, sample(), [far])["accepted"])
        self.assertEqual(consensus(vote, dict(vote, line=2)), "unstable")
        self.assertEqual(consensus(vote, dict(vote, verdict="plausible")), "plausible")
        with self.assertRaises(ValueError):
            reconsider(lambda *_: {}, 40, sample(), [self.line])

    def test_schema_limits_pairs_and_preserves_none(self):
        calls = []
        def chat(prompt, payload, schema):
            calls.append(payload["pairs"])
            self.assertEqual(payload["pairs"], schema["properties"]["pair"]["enum"])
            return dict(pair=payload["pairs"][0], verdict="none", reason="Другая тема")
        boundary = dict(self.line, start=29, end=30)
        distant = dict(self.line, start=29.1, end=30)
        r = reconsider(chat, 40, sample(), [self.line, boundary, distant])
        self.assertEqual(calls, [["E1-L1", "E1-L2"], ["E1-L2", "E1-L1"]])
        self.assertEqual(r["verdict"], "none")
        self.assertNotIn("link", r)
        reconsider(chat, 40, sample(), [distant])
        self.assertEqual(len(calls), 2)
