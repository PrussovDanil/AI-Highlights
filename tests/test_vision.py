import json
import unittest
from unittest.mock import Mock

from app.vision import describe, times


class VisionTests(unittest.TestCase):
    def test_sample_centers_are_inside_source(self):
        self.assertEqual(times(9, 15, 3), [10, 12, 14])
        for args in [(-1, 3), (2, 2), (1, 122), (0, 1, 13), (0, float("nan"))]:
            with self.assertRaises(ValueError):
                times(*args)

    def api(self, evidence="frames", frame=1, reason="stop"):
        api = Mock()
        content = json.dumps(dict(visible="смена плана", moment="неясно",
                                  evidence=evidence, frame=frame))
        api.request.return_value = dict(choices=[dict(finish_reason=reason,
                                                      message=dict(content=content))])
        return api

    def test_blind_request_excludes_transcript(self):
        first, second = self.api(), self.api("both")
        for api, text in [(first, ""), (second, "<test>")]:
            describe(api, [b"a", b"b"], text)
        a, b = [m.request.call_args.args[1]["messages"][1]["content"] for m in (first, second)]
        self.assertEqual(a, b[:-1])
        self.assertEqual(len(a), 4)
        self.assertNotIn("<test>", b[-1]["text"])

    def test_reject_invalid_evidence(self):
        for api in [self.api("speech"), self.api(frame=2), self.api(frame=True),
                    self.api(reason="length")]:
            with self.assertRaises(ValueError):
                describe(api, [b"frame"])
        with self.assertRaises(ValueError):
            describe(self.api(), [])

    def test_speech_first_diagnostic(self):
        api = self.api("speech", 0)
        describe(api, [b"frame"], "проверка", speech_first=True)
        blocks = api.request.call_args.args[1]["messages"][1]["content"]
        self.assertIn("проверка", blocks[0]["text"])
        self.assertEqual(blocks[2]["type"], "image_url")
        self.assertEqual(blocks[-1]["type"], "text")
