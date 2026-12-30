"""Notify the paired owner only for named experiment runs."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from app.notify_api import Telegram
from app.notify_key import protect

OWNER = Path("secrets/notify-owner.dpapi")
LABELS = {"workspace.dialogue20": "Поиск смешных диалогов",
          "workspace.laugh20": "Проверка срабатываний смеха",
          "workspace.gap20": "Проверка пропусков"}
LAUNCH = Path("workspace/last-review-launch.json")


def record_launch(module: str, since: int) -> None:
    from app.recording_cache import atomic_json
    try:
        atomic_json(LAUNCH, {"module": module, "started": since / 1e9})
    except OSError:
        print("Не удалось сохранить время запуска.", file=sys.stderr)


def notify(label: str, code: int, seconds: float, module: str = "", since: int = 0) -> bool:
    try:
        identity = json.loads(protect(OWNER.read_bytes(), decrypt=True))
        owner = identity["owner"]
        api = Telegram()
        if type(owner) is not int or owner <= 0 or api.call("getMe")["id"] != identity["bot"]:
            raise ValueError("Invalid binding")
        status = ("✅ Завершено" if code == 0 else "⏹ Остановлено" if code in
                  (130, -1073741510, 3221225786) else f"❌ Ошибка (код {code})")
        text = f"AI Highlights · {label}\n{status} · {int(seconds)//60} мин {int(seconds)%60} с"
        extra = {}
        if code == 0 and module in LABELS and since:
            from app.review_offer import offer
            try:
                extra = offer(module, since, owner, identity["bot"])
            except (OSError, ValueError, KeyError, TypeError):
                text += "\nНе удалось подготовить оценку."
        api.call("sendMessage", chat_id=owner, text=text, protect_content=True, **extra)
        return True
    except Exception:
        print("Telegram: доставка не подтверждена.", file=sys.stderr)
        return False


def main(args: list[str]) -> int:
    if not args:
        raise SystemExit("Укажите модуль и аргументы")
    label = LABELS.get(args[0]) if args[1:] == ["run"] else None
    started = time.monotonic()
    since = time.time_ns()
    if label:
        record_launch(args[0], since)
    code = 1
    try:
        code = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", *args],
                              env={**os.environ, "AIH_CHECKED": "1"}, check=False).returncode
    except KeyboardInterrupt:
        code = 130
    finally:
        if label:
            notify(label, code, time.monotonic() - started, args[0], since)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
