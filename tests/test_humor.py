import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.humor import detect, humor_session


class HumorTests(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        self.text = "А: Смотри\n\nБ: Да?\nА: Уже поздно\nБ: Отлично"
        self.one = dict(start=1, end=3, kind="irony")
        self.two = dict(start=3, end=4, kind="absurd")

    def reply(self, events, finish="stop"):
        self.api.request.return_value = {"choices": [{
            "finish_reason": finish, "message": {"content": json.dumps({"events": events})}}]}

    def test_two_beats_keep_shared_line_and_remove_exact_duplicates(self):
        self.reply([self.two, self.one, self.one])
        found = detect(self.api, self.text)
        self.assertEqual(len(found), 2)
        self.assertEqual(found[0]["dialogue"], ["А: Смотри", "Б: Да?", "А: Уже поздно"])
        self.assertEqual(found[1]["dialogue"], ["А: Уже поздно", "Б: Отлично"])
        self.assertEqual(found[0]["unit"], "line")

    def test_no_joke(self):
        self.reply([])
        self.assertEqual(detect(self.api, self.text), [])

    def test_independent_visual_input(self):
        self.reply([dict(start=1, end=2, kind="movement")])
        result = detect(self.api, (b"one", b"two"))
        self.assertEqual(result[0]["unit"], "frame")
        self.assertEqual(result[0]["dialogue"], [])
        parts = self.api.request.call_args.args[1]["messages"][1]["content"]
        self.assertEqual([p["text"] for p in parts if "text" in p], ["Кадр 1", "Кадр 2"])
        with self.assertRaises(ValueError):
            detect(self.api, self.text)

    def test_reject_invalid_events(self):
        for events in [None, [self.one] * 4, [{}], [False], [dict(self.one, start=True)],
                       [dict(self.one, start=3)], [dict(self.one, start=0)],
                       [dict(self.one, end=5)], [dict(self.one, kind="fail")]]:
            self.reply(events)
            with self.assertRaises(ValueError):
                detect(self.api, self.text)

    def test_incomplete_reply_is_not_abstention(self):
        self.reply([], "length")
        with self.assertRaises(ValueError):
            detect(self.api, self.text)
        self.api.request.return_value = {"choices": []}
        with self.assertRaises(ValueError):
            detect(self.api, self.text)

    def test_limits_before_inference(self):
        for src in ["a", "x\n"*61, "a\n"+"z"*1400, (), (b"a", b""), (b"x",)*13]:
            with self.assertRaises(ValueError):
                detect(self.api, src)
        self.api.request.assert_not_called()

    def test_gentle_only_with_pause(self):
        with self.assertRaises(ValueError), humor_session(SimpleNamespace(profile="fast")):
            self.fail()
        rt = SimpleNamespace(profile="gentle", gpu_index=0, cpu_threads=1)
        with patch("app.humor.monitor"), patch("app.humor.managed") as managed, \
                patch("app.humor.time.sleep") as sleep:
            with humor_session(rt) as analyze:
                analyze(self.text)
            sleep.assert_called_once_with(5)
            managed.return_value.__enter__.return_value.assert_called_once_with(self.text)

    def test_none_slots_and_mixed_output(self):
        empty = dict(kind="none", start=0, end=0)
        self.reply([self.one, empty, empty])
        self.assertEqual(len(detect(self.api, self.text)), 1)
        self.reply([dict(empty, start=1)])
        with self.assertRaises(ValueError):
            detect(self.api, self.text)


class CueTests(unittest.TestCase):
    def test_separate_reversals(self):
        from app.dialogue_cues import dialogue_cues
        found = dialogue_cues("Почини дверь!\nКакую?\nЯ не чиню дверь, а ломаю.\n"
                              "Попробуем фокус.\nОй.\nТакой фокус мне не нравится.")
        self.assertEqual([(x["start"], x["end"]) for x in found], [(1, 3), (4, 6)])

    def test_no_plain_repetition(self):
        from app.dialogue_cues import dialogue_cues
        self.assertEqual(dialogue_cues("discord: Иду направо.\nmicrophone: Тоже направо."), [])
        self.assertEqual(dialogue_cues("Играем?\nДа.\nНе знаю."), [])

    def test_question_and_correction(self):
        from app.dialogue_cues import dialogue_cues
        found = dialogue_cues("discord: Зачем?\nmicrophone: Не знаю.\nТам дверь.\nА не окно.")
        self.assertEqual([x["kind"] for x in found], ["reversal", "correction"])

    def test_short_range_only(self):
        from app.dialogue_cues import dialogue_cues
        self.assertEqual(dialogue_cues("Салют!\n" + "Ой\n"*5 + "Салют мне не нравится."), [])

    def test_shared_span_retains_both_sources(self):
        from app.humor import review_dialogue
        line = "Почему?\nНе знаю."
        item = dict(start=1, end=2, unit="line", dialogue=line.splitlines(), kind="absurd")
        result = review_dialogue(line, lambda _: {"events": [item]})
        self.assertEqual(len(result["events"]), 1)
        self.assertEqual(result["events"][0]["evidence"], {"cue": "reversal", "model": "absurd"})
        failed = review_dialogue(line, lambda _: {"error": "invalid"})
        self.assertEqual(failed["model_error"], "invalid")
        self.assertEqual(len(failed["events"]), 1)
