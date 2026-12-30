import contextlib
import io
import unittest
from unittest.mock import patch

from app import checked


class CompletionTests(unittest.TestCase):
    def setUp(self):
        self.record = self.enterContext(patch.object(checked, "record_launch"))

    def test_offer_only_after_success(self):
        with patch.object(checked, "OWNER"), patch.object(
            checked, "protect", return_value=b'{"owner":11,"bot":22}'
        ), patch.object(checked, "Telegram") as client, patch("app.review_offer.offer") as offer:
            api = client.return_value
            api.call.return_value = {"id": 22}
            offer.return_value = {"reply_markup": {"inline_keyboard": []}}
            checked.notify("demo", 1, 2, "workspace.gap20", 42)
            offer.assert_not_called()
            checked.notify("demo", 0, 2, "workspace.gap20", 42)
            offer.assert_called_once_with("workspace.gap20", 42, 11, 22)
            self.assertIn("reply_markup", api.call.call_args.kwargs)

    def test_silent_commands(self):
        with patch.object(checked, "notify") as send, patch.object(checked.subprocess, "run") as run:
            for args in (["unittest"], ["pip", "check"], ["other", "run"],
                         ["workspace.dialogue20", "plan"], ["workspace.gap20", "plan"]):
                for code in (0, 1):
                    run.return_value.returncode = code
                    self.assertEqual(checked.main(args), code)
            send.assert_not_called()
            self.record.assert_not_called()

    def test_results(self):
        for result, status in [(0, "Завершено"), (7, "Ошибка"), (130, "Остановлено")]:
            with self.subTest(result=result), patch.object(checked, "OWNER"), patch.object(
                checked, "protect", return_value=b'{"owner":11,"bot":22}'
            ), patch.object(checked, "Telegram") as client, patch.object(checked.subprocess, "run") as run:
                api = client.return_value
                api.call.return_value = {"id": 22}
                if result == 130:
                    run.side_effect = KeyboardInterrupt
                run.return_value.returncode = result
                self.assertEqual(checked.main(["workspace.dialogue20", "run"]), result)
                self.assertEqual(api.call.call_count, 2)
                sent = api.call.call_args
                self.assertEqual(sent.args, ("sendMessage",))
                self.assertEqual(sent.kwargs["chat_id"], 11)
                self.assertTrue(sent.kwargs["protect_content"])
                self.assertIn(status, sent.kwargs["text"])
                self.assertIn("Поиск смешных диалогов", sent.kwargs["text"])
                self.assertEqual(run.call_args.kwargs["env"]["AIH_CHECKED"], "1")

    def test_binding_mismatch(self):
        with patch.object(checked, "OWNER"), patch.object(
            checked, "protect", return_value=b'{"owner":11,"bot":22}'
        ), patch.object(checked, "Telegram") as client, contextlib.redirect_stderr(io.StringIO()):
            client.return_value.call.return_value = {"id": 23}
            self.assertFalse(checked.notify("test", 0, 5))
            client.return_value.call.assert_called_once_with("getMe")

    def test_unavailable(self):
        with patch.object(checked, "OWNER") as owner, patch.object(
            checked.subprocess, "run"
        ) as run, contextlib.redirect_stderr(io.StringIO()) as errors:
            owner.read_bytes.side_effect = OSError("sensitive")
            run.return_value.returncode = 0
            self.assertEqual(checked.main(["workspace.gap20", "run"]), 0)
            self.assertNotIn("sensitive", errors.getvalue())
            self.assertIn("Telegram", errors.getvalue())
