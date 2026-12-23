import json
import unittest
from unittest.mock import Mock

from app.modal_cause import ask, audio_cues, payload


class ModalTests(unittest.TestCase):
    def setUp(self):
        self.lines = [dict(at=-2, channel="discord", text="ой", comment="secret")]
        self.cues = dict(events=[], loudest_dbfs=[], cause="secret")
        self.frames = [(-2, b"\xff\xd8a"), (0, b"\xff\xd8b")]

    def test_four_conditions(self):
        prompts = set()
        for mode in range(4):
            body = payload(self.lines, self.cues if mode & 1 else None,
                           self.frames if mode & 2 else [])
            self.assertNotIn("secret", json.dumps(body))
            prompts.add(body["messages"][0]["content"])
            content = body["messages"][1]["content"]
            self.assertEqual(len(content), 5 if mode & 2 else 1)
            self.assertEqual("A3" in json.loads(content[0]["text"]), bool(mode & 1))
        self.assertEqual(len(prompts), 1)

    def test_invalid_modalities(self):
        with self.assertRaises(ValueError):
            payload(self.lines, None, self.frames[::-1])
        with self.assertRaises(ValueError):
            payload([dict(self.lines[0], channel="other")], None, [])

    def test_peak_spacing_and_threshold(self):
        bands = [dict(at=t, db=db, scores=dict(impact=p))
                 for t, db, p in [(-1, -10, .49), (-.6, -6, .5), (2, -8, 0)]]
        self.assertEqual(audio_cues(bands), dict(events=[(-.6, "impact", .5)],
                                                 loudest_dbfs=[(-.6, -6), (2, -8)]))
        with self.assertRaises(ValueError):
            audio_cues([dict(at=0, db=float("nan"), scores={})])

    def test_output(self):
        api = Mock()
        result = dict(goal="?", outcome="?", why="?", cause="unknown")
        choice = dict(finish_reason="stop", message=dict(content=json.dumps(result)))
        api.request.return_value = dict(choices=[choice])
        self.assertEqual(ask(api, {}), result)
        choice["finish_reason"] = "length"
        with self.assertRaises(ValueError):
            ask(api, {})
