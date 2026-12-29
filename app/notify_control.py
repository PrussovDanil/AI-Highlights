"""Two fixed test actions. Telegram cannot supply a path, executable or arguments."""
import os
from pathlib import Path
import secrets
import subprocess
import time

from app.night_runtime import Halt, exclusive
from app.notify_api import Telegram

TARGET = Path("workspace/hd-april-holdout-v2")
LOCK_ROOT = Path("workspace/night")
MODULE = "workspace.hd_corrected"
ENTRY = Path("workspace/hd_corrected.py")
ACTIONS = {"stop": "Остановить тест", "resume": "Продолжить тест"}
TTL = 90


def busy() -> bool:
    try:
        with exclusive(LOCK_ROOT):
            return False
    except Halt as exc:
        if str(exc) != "busy":
            raise
        return True


def launch(folder: Path) -> subprocess.Popen:
    env = dict(os.environ, HF_HUB_OFFLINE="1", OMP_NUM_THREADS="1",
               MKL_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    python = Path(".venv/Scripts/python.exe").resolve(strict=True)
    with (folder/"telegram-run.log").open("ab") as log:
        return subprocess.Popen([str(python), "-B", "-X", "utf8", "-u", "-m", MODULE, "resume"],
                                cwd=Path.cwd(), env=env, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=subprocess.STDOUT,
                                creationflags=subprocess.CREATE_NO_WINDOW)


class Control:
    def __init__(self, folder: Path, owner: int):
        self.folder = folder
        self.owner = owner
        self.pending: tuple[str, str, int, float] | None = None
        self.child: subprocess.Popen | None = None

    def enabled(self) -> bool:
        return (self.folder.resolve() == TARGET.resolve() and self.folder.is_dir()
                and (self.folder/"progress.json").is_file()
                and ENTRY.is_file())

    def request(self, api: Telegram, action: str, date: int) -> str:
        self.pending = None
        if action not in ACTIONS or not self.enabled():
            return "Для этой подборки управление недоступно."
        if not -15 <= time.time()-date <= TTL:
            return "Команда устарела. Нажми кнопку ещё раз."
        if (self.folder/"ready.json").exists():
            return "Подборка уже готова."
        token = secrets.token_urlsafe(16)
        prompt = ("Готовые блоки сохранятся. Незавершённый блок будет обработан заново."
                  if action == "stop" else "Продолжу с сохранённого места с защитой gentle.")
        sent = api.call("sendMessage", chat_id=self.owner, protect_content=True,
                        text=f"{ACTIONS[action]}?\n{prompt}\nПодтверждение действует 90 секунд.",
                        reply_markup={"inline_keyboard": [[
                            {"text": "Подтвердить", "callback_data": "ok:"+token},
                            {"text": "Отмена", "callback_data": "no:"+token}]]})
        self.pending = (action, token, sent["message_id"], time.monotonic()+TTL)
        return ""

    def confirm(self, query: dict) -> str | None:
        message = query.get("message", {})
        chat = message.get("chat", {})
        sender = query.get("from", {})
        if (sender.get("id") != self.owner or sender.get("is_bot") is not False
                or chat.get("type") != "private" or chat.get("id") != self.owner):
            return None
        expired = "Подтверждение недействительно. Отправь команду заново."
        if not self.pending:
            return expired
        action, token, message_id, deadline = self.pending
        data = query.get("data")
        if message.get("message_id") != message_id or data not in ("ok:"+token, "no:"+token):
            return expired
        self.pending = None
        if time.monotonic() >= deadline:
            return expired
        if data == "no:"+token:
            return "Отменено. Состояние теста не изменилось."
        try:
            return self.apply(action)
        except (OSError, Halt, subprocess.SubprocessError):
            return "Не удалось выполнить команду. Проверь журнал на ноутбуке."

    def apply(self, action: str) -> str:
        if not self.enabled() or action not in ACTIONS:
            return "Управление недоступно."
        folder = self.folder
        if (folder/"ready.json").exists():
            return "Подборка уже готова."
        locked = busy()
        stopped = (folder/"STOP").exists()
        if action == "stop":
            if stopped:
                return "Остановка уже запрошена." if locked else "Тест уже остановлен."
            if not locked:
                return "Тест не запущен или ещё готовится к запуску."
            (folder/"MANUAL").touch()
            (folder/"STOP").touch()
            return "Запрос на остановку принят. Дождись сообщения об остановке."
        if locked or (self.child is not None and self.child.poll() is None):
            return "Процесс ещё завершает работу." if stopped else "Тест уже запускается или работает."
        if not stopped and (folder/"samples.jsonl").stat().st_mtime > time.time()-90:
            return "Есть свежие показания. Повторный запуск отменён."
        self.child = launch(folder)
        return "Запускаю продолжение теста. Проверяю запись и датчики."

    def failure(self) -> bool:
        if self.child is None or self.child.poll() is None:
            return False
        child, self.child = self.child, None
        return bool(child.returncode) and not (self.folder/"STOP").exists()
