"""Inspect OBS sources in the configured Resolve bin without decoding media."""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.events import Event, write_event
from app.probe import ProbeError, probe
from app.resolve import snapshot
from app.resolve_inventory import InventoryError
from app.settings import ConfigError, Settings, load_settings


def inspect_bin(settings: Settings) -> dict[str, Any]:
    pool = snapshot(settings.source_bin)
    sources = []
    for clip in pool.clips:
        if not clip.path or not clip.video_codec:
            continue
        source: dict[str, Any] = {
            "uid": clip.uid, "folder": clip.folder, "name": clip.name, "path": clip.path,
        }
        try:
            if not clip.available:
                raise ProbeError("Исходник недоступен для чтения.")
            source["metadata"] = probe(Path(clip.path), settings.tracks)
        except ProbeError as exc:
            source["error"] = str(exc)
        sources.append(source)
    if not sources:
        raise InventoryError("В указанном ящике нет файлов с видеокодеком.")
    return {
        "project": pool.project, "source_bin": settings.source_bin,
        "created_utc": datetime.now(timezone.utc).isoformat(), "sources": sources,
    }


def summary(report: dict[str, Any]) -> str:
    lines = [f"{report['project']} / {report['source_bin']} — видео: {len(report['sources'])}"]
    for source in report["sources"]:
        lines.append(f"{source['folder']}/{source['name']}")
        if "error" in source:
            lines.append(f"  Ошибка: {source['error']}")
            continue
        metadata = source["metadata"]
        video = metadata["video"]
        lines.append(
            f"  {video['codec']} {video['width']}×{video['height']} "
            f"{video['avg_frame_rate']} fps, {metadata['duration']} с"
        )
        for audio in metadata["audio"]:
            lines.append(
                f"  A{audio['obs']} {audio['role']} → 0:{audio['index']} "
                f"({audio['codec']}, {audio['channels']} кан., {audio['sample_rate']} Гц), "
                f"Δ начала/конца к видео: {audio['start_offset_ms']:+.3f}/"
                f"{audio['end_offset_ms']:+.3f} мс"
            )
    return "\n".join(lines)


def save_report(payload: str) -> Path:
    directory = Path("workspace")
    directory.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target = directory / f"media-{stamp}.json"
    with target.open("x", encoding="utf-8") as stream:
        stream.write(payload + "\n")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="Метаданные видео из выбранного ящика Resolve")
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument("--json", action="store_true", help="Вывести JSON с полными путями")
    parser.add_argument("--save", action="store_true", help="Сохранить новый JSON в workspace")
    args = parser.parse_args()
    level = "INFO"
    failed = True
    try:
        settings = load_settings(args.config)
        level = settings.log_level
        report = inspect_bin(settings)
        payload = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
        print(payload if args.json else summary(report))
        if args.save:
            print(f"Отчёт: {save_report(payload)}", file=sys.stderr)
        failed = any("error" in source for source in report["sources"])
    except (ConfigError, InventoryError) as exc:
        print(exc, file=sys.stderr)
    except OSError:
        print("Проверьте доступ к процессам и каталогу workspace.", file=sys.stderr)
    try:
        write_event(Event.MEDIA_FAILED if failed else Event.MEDIA_VALID, level)
    except OSError:
        print("Не удалось записать журнал.", file=sys.stderr)
        return 2
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
