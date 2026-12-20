"""Validate local configuration without loading models or contacting providers."""

import argparse
import sys
from pathlib import Path

from app.credentials import load_credentials
from app.events import Event, write_event
from app.settings import ConfigError, load_settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Проверка настроек AI Highlights")
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    args = parser.parse_args()
    try:
        settings = load_settings(args.config)
        load_credentials(args.config.with_name(".env"))
    except ConfigError as exc:
        print(f"Ошибка конфигурации. {exc}", file=sys.stderr)
        event, level = Event.CONFIG_INVALID, "ERROR"
    else:
        tracks = settings.tracks
        print(f"Игровой профиль {settings.game.name}")
        runtime = settings.runtime
        print(f"Микрофон A{tracks.microphone}, Discord A{tracks.discord}, "
              f"игра A{tracks.game}, без анализа A{tracks.other}")
        device = f"cuda:{runtime.gpu_index}" if runtime.device == "cuda" else "cpu"
        print(f"{runtime.model}, {device}, {runtime.compute_type}, потоков CPU {runtime.cpu_threads}")
        event, level = Event.CONFIG_VALID, settings.log_level
    try:
        write_event(event, level)
    except OSError:
        print("Не удалось записать журнал в logs.", file=sys.stderr)
        return 2
    return int(event is Event.CONFIG_INVALID)


if __name__ == "__main__":
    raise SystemExit(main())
