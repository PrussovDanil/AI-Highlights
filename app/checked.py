"""Notify the paired owner only for named experiment runs."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from app import experiments
from app.notify_api import Telegram
from app.notify_key import protect

OWNER = Path("secrets/notify-owner.dpapi")
LABELS = {k: v["title"] for k, v in experiments.DEFAULTS.items()}
LAUNCH = Path("workspace/last-review-launch.json")


def record_launch(module: str, since: int) -> None:
    try:
        experiments.record(module, since, LAUNCH)
    except (OSError, ValueError):
        print("Не удалось сохранить время запуска.", file=sys.stderr)


def notify(label: str, code: int, seconds: float, module: str = "", since: int = 0) -> bool:
    try:
        if since:
            experiments.finish(module, since, code, seconds)
    except (OSError, ValueError, KeyError):
        print("Не удалось обновить историю.", file=sys.stderr)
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
        if since:
            from app.notify_state import local_time
            text += f"\nЗапуск · {local_time(since/1e9)}"
        if code == 0 and module and since:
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
    try:
        spec = experiments.definition(args[0]) if args[1:] == ["run"] else None
    except (OSError, ValueError):
        print("Ошибка описания эксперимента. Уведомления отключены.", file=sys.stderr)
        spec = None
    label = spec["title"] if spec else None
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
