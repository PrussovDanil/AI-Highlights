import unittest

from app.laugh_context import priority_key
from app.personal import features, rank
from app.scene_review import _context_buttons
from app.scoring import select_scenes


def laugh(t, **kw):
    return dict(dict(start=t-.5, end=t+.5, peak=t, role="microphone",
                     score=.2, tier="confident", category="laughter"), **kw)


def say(t, text, role="discord"):
    return dict(start=t, end=t+1, text=text, role=role)


class LaughContextTests(unittest.TestCase):
    def test_delayed_exchange(self):
        rows = [say(5, "Ты справишься?"), say(11, "Абсолютно!", "microphone")]
        scene, = select_scenes(rows, [laugh(24)], 0, 50)
        link, = scene["laugh_context"]
        self.assertEqual((link["link"], link["setup"], link["response"]), ("exchange", 5, 11))
        self.assertLessEqual(scene["start"], 5)
        self.assertIn("Возможная завязка", _context_buttons(scene))
        self.assertIn("Ответ", _context_buttons(scene))

    def test_late_explanation_and_two_waves(self):
        lines = [say(8, "Как ты промахнулся?"), say(14, "Ладно."),
                 say(22, "Я думал, ты тоже промахнёшься.", "microphone")]
        first, second = sorted(select_scenes(lines, [laugh(10), laugh(18), laugh(55)], 0, 65),
                               key=lambda s: s["start"])
        self.assertEqual(first["laugh_context"][0]["link"], "callback")
        self.assertLessEqual(first["start"], 8)
        self.assertGreaterEqual(first["end"], 23)
        self.assertLessEqual(first["end"], second["start"])
        self.assertTrue(any("повторный" in s for s in first["reasons"]))

    def test_visual_fallback_and_bad_transcript(self):
        rows = [say(19, "Субтитры сделал Someone"), dict(say(18, "Причина?"), review=["timing"])]
        scene, = select_scenes(rows, [laugh(20)], 0, 40)
        self.assertEqual(scene["laugh_context"][0]["link"], "unknown")
        self.assertLessEqual(scene["start"], 5)
        self.assertEqual(_context_buttons(scene), "")

    def test_confirmed_laugh_ahead_of_high_scoring_dialogue(self):
        event = laugh(20, score=.07, tier="candidate", feedback="confirmed")
        scene, = select_scenes([], [event], 0, 40)
        other = dict(start=45, end=55, peak=50, score=100)
        self.assertIs(sorted([other, scene], key=priority_key)[0], scene)
        self.assertEqual(rank([other, scene], [event], [], .1)[0]["peak"], 20)
        self.assertEqual(features(scene, [event], .1)[0], 1)
        for status in ("rejected", "uncertain"):
            self.assertEqual(features(scene, [laugh(20, feedback=status)], .1)[0], 0)

    def test_unrelated_waves_and_continuous_laughter(self):
        rows = select_scenes([say(2, "Поехали!"), say(12, "Сколько времени?")],
                             [laugh(8), laugh(16)], 0, 20)
        self.assertEqual(len(rows), 2)
        many = sorted(select_scenes([], [laugh(i) for i in range(1, 260, 2)], 0, 260),
                      key=lambda s: s["start"])
        self.assertGreater(len(many), 1)
        self.assertTrue(all(0 <= s["start"] <= s["peak"] < s["end"] <= 260
                            and s["end"]-s["start"] <= 120 for s in many))
        self.assertTrue(all(a["end"] <= b["start"] for a, b in zip(many, many[1:])))

    def test_stale_question_after_topic_change(self):
        rows = [say(1, "Ты едешь?"), say(3, "Завтра.", "microphone"), say(11, "Смотри сюда.")]
        scene, = select_scenes(rows, [laugh(14)], 0, 25)
        self.assertEqual(scene["laugh_context"][0]["link"], "nearby")

    def test_filler_and_same_voice_repetition(self):
        for rows in ([say(2, "Ладно, закончим."), say(6, "Ну ладно, пока.")],
                     [say(2, "Нажимаю кнопку"), say(6, "Кнопку нажимаю.")]):
            scene, = select_scenes(rows, [laugh(8)], 0, 25)
            self.assertEqual(scene["laugh_context"][0]["link"], "nearby")

    def test_quick_self_answer_and_listener(self):
        rows = [say(5, "Что будем готовить?"), say(7, "Готовить не будем.")]
        listener, = select_scenes(rows, [laugh(9)], 0, 15)
        speaker, = select_scenes(rows, [laugh(9, role="discord")], 0, 15)
        self.assertTrue(listener["laugh_context"][0]["self_answer"])
        self.assertGreater(listener["score"], speaker["score"])

    def test_pivot_preserves_attempt(self):
        rows = [say(22, "Опять упал."), say(24, "Зато красиво!")]
        scene, = select_scenes(rows, [laugh(26)], 0, 45)
        self.assertEqual(scene["laugh_context"][0]["link"], "pivot")
        self.assertLessEqual(scene["start"], 2)

    def test_weak_second_voice_gets_smaller_bonus(self):
        strong, = select_scenes([], [laugh(7), laugh(8, role="discord")], 0, 15)
        weak, = select_scenes([], [laugh(7), laugh(8, role="discord", tier="candidate", score=.06)], 0, 15)
        self.assertLess(weak["score"], strong["score"])

    def test_earlier_reaction_context_respects_left_limit(self):
        from app.scene_meaning import extend_context
        scene = dict(start=35, end=49, peak=40, laugh_context=[dict(first=40, link="nearby")])
        lines = [say(16, "Начинаем трансляцию!")]
        self.assertEqual(extend_context(scene, lines, [laugh(19)], 12, 60)["start"], 15.5)
        self.assertEqual(extend_context(scene, lines, [laugh(19)], 20, 60)["start"], 35)
        self.assertEqual(extend_context(scene, lines, [laugh(19, feedback="rejected")], 12, 60)["start"], 35)

    def test_interjection_inside_question_is_not_an_answer(self):
        question = dict(say(4, "Куда он ушёл?"), end=7)
        scene, = select_scenes([question, say(5, "Спасибо.", "microphone")], [laugh(8)], 0, 20)
        self.assertEqual(scene["laugh_context"][0]["link"], "nearby")
        crossing = dict(say(6.5, "За угол.", "microphone"), end=8)
        scene, = select_scenes([question, crossing], [laugh(9)], 0, 20)
        self.assertEqual(scene["laugh_context"][0]["link"], "exchange")

    def test_unclear_reaction_preserves_recent_chat_reference(self):
        from app.scene_meaning import extend_context
        scene = dict(start=35, end=50, peak=40, laugh_context=[dict(first=40, link="nearby")])
        lines = [say(12, "Что там написано?")]
        self.assertEqual(extend_context(scene, lines, [], 0, 60)["start"], 10)
        self.assertEqual(extend_context(scene, lines, [], 11, 60)["start"], 11)
        self.assertEqual(extend_context(scene, lines, [], 20, 60)["start"], 35)
        self.assertEqual(extend_context(scene, [dict(lines[0], review=["timing"])], [], 0, 60)["start"], 35)

    def test_whole_exchange_across_laughter(self):
        lines = [say(7, "Кто чинит телепорт?"), say(11, "Я чиню телепорт."),
                 say(16, "Телепорт сломался?"), say(21, "Я сломал телепорт!", "microphone")]
        scene, = select_scenes(lines, [laugh(10), laugh(20)], 0, 50)
        self.assertLessEqual(scene["start"], 7)
        self.assertGreaterEqual(scene["end"], 22)

    def test_delayed_payoff_keeps_next_setup(self):
        lines = [say(8, "Начальник обещал ремонт."), say(13, "Я начальник."),
                 say(17, "Про какой ремонт?"), say(21, "Начальник передумал."),
                 say(48, "Куда бежим?")]
        a, b = sorted(select_scenes(lines, [laugh(10), laugh(50)], 0, 60),
                      key=lambda s: s["start"])
        self.assertGreaterEqual(a["end"], 22)
        self.assertLessEqual(a["end"], b["start"])
        self.assertLessEqual(b["start"], 48)

    def test_silence_and_unverified_replies_do_not_connect(self):
        lines = [say(10, "Сломал телепорт."), dict(say(16, "Сломал телепорт?"), review=["timing"]),
                 say(30, "Куда едем?")]
        a, b = sorted(select_scenes(lines, [laugh(10), laugh(31)], 0, 45),
                      key=lambda s: s["start"])
        self.assertLess(a["end"], 30)
        self.assertLessEqual(a["end"], b["start"])
