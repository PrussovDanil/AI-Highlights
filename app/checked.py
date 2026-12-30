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
          "workspace.gap20": "Проверка пропусков"}


def notify(label: str, code: int, seconds: float) -> bool:
    try:
        identity = json.loads(protect(OWNER.read_bytes(), decrypt=True))
        owner = identity["owner"]
        api = Telegram()
        if type(owner) is not int or owner <= 0 or api.call("getMe")["id"] != identity["bot"]:
            raise ValueError("Invalid binding")
        status = ("✅ Завершено" if code == 0 else "⏹ Остановлено" if code in
                  (130, -1073741510, 3221225786) else f"❌ Ошибка (код {code})")
        text = f"AI Highlights · {label}\n{status} · {int(seconds)//60} мин {int(seconds)%60} с"
        api.call("sendMessage", chat_id=owner, text=text, protect_content=True)
        return True
    except Exception:
        print("Telegram: доставка не подтверждена.", file=sys.stderr)
        return False


def main(args: list[str]) -> int:
    if not args:
        raise SystemExit("Укажите модуль и аргументы")
    label = LABELS.get(args[0]) if args[1:] == ["run"] else None
    started = time.monotonic()
    code = 1
    try:
        code = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", *args],
                              env={**os.environ, "AIH_CHECKED": "1"}, check=False).returncode
    except KeyboardInterrupt:
        code = 130
    finally:
        if label:
            notify(label, code, time.monotonic() - started)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
