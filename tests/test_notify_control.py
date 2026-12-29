import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from app import notify_bot as bot
from app import notify_control as actions


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        (self.folder/"progress.json").touch()
        self.enterContext(patch.object(actions, "TARGET", self.folder))
        self.enterContext(patch.object(actions, "ENTRY", self.folder/"progress.json"))
        self.busy = self.enterContext(patch.object(actions, "busy", return_value=True))
        self.real_launch = actions.launch
        self.launch = self.enterContext(patch.object(actions, "launch"))
        self.launch.return_value.poll.return_value = None
        self.control = actions.Control(self.folder, 123)
        self.api = Mock()
        self.api.call.return_value = {"message_id": 31}
        self.message = dict(chat=dict(type="private", id=123), date=int(time.time()),
                            **{"from": dict(id=123, is_bot=False)})

    def ask(self, text):
        bot.handle(self.api, self.control, {"message": dict(self.message, text=text)})
        self.assertIsNotNone(self.control.pending)
        return {"callback_query": {"id": "test", "from": self.message["from"],
                                   "message": dict(message_id=31, chat=self.message["chat"]),
                                   "data": "ok:"+self.control.pending[1]}}

    def test_confirm_once_and_resume(self):
        update = self.ask("Остановить тест")
        self.assertFalse((self.folder/"STOP").exists())
        bot.handle(self.api, self.control, update)
        self.assertTrue((self.folder/"STOP").exists())
        self.assertTrue((self.folder/"MANUAL").exists())
        bot.handle(self.api, self.control, self.ask("/resume"))
        self.launch.assert_not_called()
        self.busy.return_value = False
        update = self.ask("Продолжить тест")
        bot.handle(self.api, self.control, update)
        bot.handle(self.api, self.control, update)
        bot.handle(self.api, self.control, self.ask("/resume"))
        self.launch.assert_called_once_with(self.folder)

    def test_wrong_account_group_or_callback(self):
        query = self.ask("/stop")["callback_query"]
        for change in [{"from": dict(id=999, is_bot=False)}, {"data": "ok:wrong"},
                       {"message": dict(message_id=32, chat=self.message["chat"])},
                       {"message": dict(message_id=31, chat=dict(type="group", id=123))}]:
            bot.handle(self.api, self.control, {"callback_query": query | change})
        self.assertFalse((self.folder/"STOP").exists())
        self.assertIsNotNone(self.control.pending)
        self.launch.assert_not_called()

    def test_cancel_timeout_and_old_commands(self):
        query = self.ask("/stop")["callback_query"]
        self.control.confirm(dict(query, data=query["data"].replace("ok:", "no:")))
        self.assertIsNone(self.control.pending)
        self.control.confirm(query)
        update = self.ask("/stop")
        with patch.object(actions.time, "monotonic", return_value=time.monotonic()+95):
            bot.handle(self.api, self.control, update)
        self.control.request(self.api, "stop", 0)
        self.assertIsNone(self.control.pending)
        self.assertFalse((self.folder/"STOP").exists())

    def test_complete_or_active(self):
        self.control.apply("resume")
        self.busy.return_value = False
        (self.folder/"samples.jsonl").touch()
        self.control.apply("resume")
        (self.folder/"ready.json").touch()
        (self.folder/"STOP").touch()
        self.control.apply("resume")
        self.launch.assert_not_called()

    def test_other_folder_is_read_only(self):
        other = actions.Control(self.folder/"other", 123)
        other.request(self.api, "resume", int(time.time()))
        self.assertIsNone(other.pending)
        self.launch.assert_not_called()

    def test_fixed_resume_arguments(self):
        with patch.object(actions.subprocess, "Popen") as start, \
                patch.object(actions.subprocess, "CREATE_NO_WINDOW", 0, create=True), \
                patch.object(Path, "resolve", return_value=Path("python.exe")):
            self.real_launch(self.folder)
        args, kwargs = start.call_args
        self.assertEqual(args[0][-3:], ["-m", "workspace.hd_corrected", "resume"])
        self.assertFalse(kwargs.get("shell", False))
        self.assertEqual(kwargs["env"]["HF_HUB_OFFLINE"], "1")
