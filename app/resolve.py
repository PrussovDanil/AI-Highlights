"""Read-only inventory of the current DaVinci Resolve project on Windows."""

import argparse
import json
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from app.resolve_inventory import Inventory, InventoryError, inventory

API = r"C:\ProgramData\Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting"
LIB = r"C:\Program Files\Blackmagic Design\DaVinci Resolve\fusionscript.dll"


def connect() -> Any:
    modules = Path(os.environ.get("RESOLVE_SCRIPT_API", API)) / "Modules"
    library = Path(os.environ.setdefault("RESOLVE_SCRIPT_LIB", LIB))
    if not (modules / "DaVinciResolveScript.py").is_file() or not library.is_file():
        raise InventoryError(
            "Проверьте установку Resolve и пути RESOLVE_SCRIPT_API и RESOLVE_SCRIPT_LIB."
        )
    sys.path.insert(0, str(modules))
    try:
        import DaVinciResolveScript as dvr

        resolve = dvr.scriptapp("Resolve")
    except Exception:
        raise InventoryError("Не удалось загрузить или вызвать API DaVinci Resolve.") from None
    finally:
        sys.path.pop(0)
    if resolve is None:
        raise InventoryError("Запустите Resolve и разрешите локальные внешние сценарии.")
    return resolve


def summary(report: Inventory) -> str:
    files = [clip for clip in report.clips if clip.path]
    videos = [clip for clip in files if clip.video_codec]
    lines = [
        f"Проект: {report.project}",
        f"Папок: {report.folders}, объектов: {len(report.clips)}, без пути: "
        f"{len(report.clips) - len(files)}",
        f"Доступно файловых объектов: {sum(c.available for c in files)}/{len(files)}. "
        f"Видео с указанным кодеком: {len(videos)}",
    ]
    for clip in files:
        if clip.video_codec or not clip.available:
            status = "доступен" if clip.available else "недоступен"
            media = f"{clip.video_codec} | {clip.fps} fps" if clip.video_codec else clip.kind
            lines.append(
                f"{clip.folder}/{clip.name} | {clip.duration} | {media} "
                f"| каналов: {clip.audio_channels or '—'} | {status}"
            )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Чтение текущего Media Pool")
    parser.add_argument("--json", action="store_true", help="Все объекты, включая локальные пути")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        try:
            data = inventory(connect())
        except InventoryError as exc:
            print(exc, file=sys.stderr)
            return 1
        print(json.dumps(asdict(data), ensure_ascii=False) if args.json else summary(data))
        return 0

    # Isolate native DLL failures and unresponsive scripting sessions.
    cmd = [sys.executable, "-X", "utf8", "-m", "app.resolve", "--worker"]
    if args.json:
        cmd.append("--json")
    try:
        result = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace",
                                timeout=60, check=False)
    except subprocess.TimeoutExpired:
        print("Нет ответа за 60 секунд. Проверьте окно Resolve и доступ к файлам.", file=sys.stderr)
        return 1
    if result.returncode:
        print(result.stderr.strip() or "Сбой процесса Resolve API.", file=sys.stderr)
        return 1
    print(result.stdout, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
