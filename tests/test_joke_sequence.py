import unittest

from app.joke_sequence import candidates, locate


class SequenceTests(unittest.TestCase):
    turns = [[1, 1, 2, "discord", "Вопрос"], [2, 3, 4, "microphone", "Ответ"],
             [3, 5, 6, "discord", "Продолжение"]]
    data = {"реплики": turns, "пики смеха": [[3, "discord"], [4.7, "discord"],
                                          [8.1, "microphone"]], "rating": 10}

    def test_blind_and_timing(self):
        calls = []

        def chat(prompt, payload, schema):
            self.assertEqual(set(payload), {"реплики", "варианты"})
            calls.append(payload["варианты"])
            return {"пара": "1-2"}

        result = locate(chat, self.data)
        self.assertEqual(calls[0], calls[1][::-1])
        self.assertEqual(result["peaks"], [[4.7, "discord"]])
        self.assertEqual((result["setup"], result["payoff"]), (1, 2))

    def test_decline(self):
        first = lambda p, data, s: {"пара": data["варианты"][0]}
        self.assertEqual(locate(first, self.data)["status"], "unstable")
        self.assertEqual(locate(lambda *a: {"пара": "нет"}, self.data)["status"], "none")
        with self.assertRaises(ValueError):
            locate(lambda *a: {"пара": "2-1"}, self.data)

    def test_gap(self):
        data = {"реплики": [self.turns[0], [2, 23, 24, "discord", "А"]]}
        self.assertEqual(locate(self.fail, data)["status"], "insufficient")
        with self.assertRaises(ValueError):
            candidates(self.turns[::-1])

    def test_question_answer(self):
        from app.joke_sequence import question_answers
        q = [1, 1, 2, "discord", "Вопрос?"]
        data = dict(self.data, реплики=[q, self.turns[1]])
        self.assertEqual(question_answers(data),
                         [dict(setup=1, payoff=2, peak=[4.7, "discord"])])
        q[3] = "microphone"
        self.assertFalse(question_answers(data))
        self.assertFalse(question_answers(self.data))
