"""Optional local credentials. Never copy these into settings or logs."""

import os
from dataclasses import dataclass
from pathlib import Path

from app.settings import ConfigError

NAMES = ("OPENAI_API_KEY", "GEMINI_API_KEY", "TELEGRAM_BOT_TOKEN")


@dataclass(frozen=True, slots=True, repr=False)
class Credentials:
    openai: str | None
    gemini: str | None
    telegram: str | None


def load_credentials(path: Path) -> Credentials:
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        lines = []
    except (OSError, UnicodeError):
        raise ConfigError("Не удалось прочитать .env в UTF-8.") from None

    local: dict[str, str] = {}
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, sep, value = line.partition("=")
        if not sep or name not in NAMES or name in local or not valid(value):
            raise ConfigError(f"Проверьте формат .env в строке {number}.")
        local[name] = value

    def get(name: str) -> str | None:
        value = os.environ.get(name, local.get(name, ""))
        if not valid(value):
            raise ConfigError(f"Недопустимый формат переменной {name}.")
        return value or None

    return Credentials(*(get(name) for name in NAMES))


def valid(value: str) -> bool:
    return all(char.isprintable() and not char.isspace() and char not in "'\"" for char in value)
