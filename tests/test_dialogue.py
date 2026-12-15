import unittest
from unittest.mock import patch

from app.dialogue import ACTIONS, context, validate
from app.local_llm import LocalModel


class DialogueTests(unittest.TestCase):
    def test_incomplete_or_truncated_answer_is_not_used(self):
        model = LocalModel(1, "example")
        for flag in (dict(stop_type="limit"), dict(truncated=True)):
            with patch.object(model, "request", return_value=dict(content="{}", **flag)):
                with self.assertRaises(ValueError):
                    model.chat("system", {}, {})

    def test_context_cannot_be_selected_as_anchor(self):
        with self.assertRaises(ValueError):
            validate(dict(action=ACTIONS[0], line=1, theme="подкол", rating=6), [{"phase": "до"}])

    def test_context_excludes_ratings_and_unreliable_speech(self):
        block = dict(start=30, end=50, picks=[dict(comment="secret")])
        lines = [dict(start=t, end=t+1, role="discord", text="текст", review=t == 39)
                 for t in (2, 15, 32, 39, 53, 63)]
        rows = context(lines, block)
        self.assertEqual([r["phase"] for r in rows], ["до", "блок", "после"])
        self.assertNotIn("secret", str(rows))
        with self.assertRaises(ValueError):
            context(lines, dict(start=50, end=171))

    def test_proposals_require_existing_anchor_and_rating(self):
        rows = [{"start": 45.5, "phase": "блок"}]
        answer = dict(action=ACTIONS[0], line=1, theme="подкол", rating=6)
        self.assertEqual(validate(answer, rows)["anchor"], rows[0])
        for change in (dict(line=0), dict(line=2), dict(line=True), dict(rating=0),
                       dict(rating=11), dict(rating=True), dict(theme=" "), dict(action="edit")):
            with self.assertRaises(ValueError):
                validate(answer | change, rows)
