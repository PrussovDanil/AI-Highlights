import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.dialogue_pairs import dialogue_session, select_pair


class DialogueTests(unittest.TestCase):
    def setUp(self):
        self.lines = "А: Уверен?\n\nБ: Да.\nБ: Уже нет."
        self.api = Mock()

    def answer(self, a=1, b=3, finish="stop"):
        body = json.dumps(dict(setup=a, payoff=b, reason="Смена уверенности"))
        self.api.request.return_value = dict(choices=[dict(
            finish_reason=finish, message=dict(content=body))])

    def test_original_dialogue_keeps_intermediate_reply(self):
        self.answer()
        result = select_pair(self.api, self.lines)
        self.assertEqual(result["dialogue"], self.lines.replace("\n\n", "\n").splitlines())

    def test_abstention(self):
        self.answer(0, 0)
        self.assertEqual(select_pair(self.api, self.lines)["dialogue"], [])

    def test_bad_lines_and_truncation(self):
        for a, b in [(0, 2), (2, 2), (3, 1), (True, 2), (1, 4), (-1, 2)]:
            self.answer(a, b)
            with self.assertRaises(ValueError):
                select_pair(self.api, self.lines)
        self.answer(finish="length")
        with self.assertRaises(ValueError):
            select_pair(self.api, self.lines)

    def test_only_images_change(self):
        self.answer()
        select_pair(self.api, self.lines)
        select_pair(self.api, self.lines, (b"jpeg",) * 4)
        text, visual = [call.args[1] for call in self.api.request.call_args_list]
        content = visual["messages"][1]["content"]
        self.assertEqual(sum(c["type"] == "image_url" for c in content), 4)
        content[:] = [c for c in content if c["type"] == "text"]
        self.assertEqual(visual, text)

    def test_input_limits(self):
        for lines in ("", "one", "x\n" * 61, "x\n" + "a" * 1400):
            with self.assertRaises(ValueError):
                select_pair(self.api, lines)
        for images in [(b"",), (b"x",) * 5]:
            with self.assertRaises(ValueError):
                select_pair(self.api, self.lines, images)
        self.api.request.assert_not_called()

    def test_guard_and_order(self):
        with self.assertRaises(ValueError), dialogue_session(SimpleNamespace(profile="fast")):
            self.fail()
        rt = SimpleNamespace(profile="gentle", gpu_index=0, cpu_threads=1)
        with patch("app.dialogue_pairs.monitor"), patch("app.dialogue_pairs.managed") as managed, \
                patch("app.dialogue_pairs.time.sleep") as sleep:
            predict = managed.return_value.__enter__.return_value
            predict.side_effect = [{"error": "invalid"}, {"setup": 1}]
            with dialogue_session(rt) as compare:
                result = compare(self.lines, (b"a",) * 4, visual_first=True)
            self.assertEqual(result["text"], {"setup": 1})
            self.assertIn("error", result["visual"])
            self.assertEqual(sleep.call_count, 2)
            self.assertEqual(predict.call_args.args[1], ())

    def test_malformed_server_response(self):
        for response in [None, {}, {"choices": []}, {"choices": [
                {"finish_reason": "stop", "message": {"content": "{"}}]}]:
            self.api.request.return_value = response
            with self.assertRaises(ValueError):
                select_pair(self.api, self.lines)
