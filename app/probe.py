"""Read the stream clocks of one local OBS recording without decoding frames."""

import json
import re
import subprocess
from dataclasses import asdict
from fractions import Fraction
from pathlib import Path
from typing import Any

from app.settings import Tracks


class ProbeError(RuntimeError):
    """A diagnostic that omits file names, tags and raw FFprobe messages."""


def _integer(value: object, minimum: int | None = None) -> int:
    if isinstance(value, str) and re.fullmatch(r"-?[0-9]+", value):
        value = int(value)
    if type(value) is not int or (minimum is not None and value < minimum):
        raise ValueError
    return value


def _positive(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]+(?:[./][0-9]+)?", value):
        raise ValueError
    if Fraction(value) <= 0:
        raise ValueError
    return value


def _name(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or value in ("N/A", "unknown"):
        raise ValueError
    return value


def _clock(stream: dict[str, Any]) -> tuple[dict[str, Any], Fraction, Fraction]:
    base = _positive(stream["time_base"])
    start = _integer(stream["start_pts"])
    length = _integer(stream["duration_ts"], 1)
    tick = Fraction(base)
    info = {
        "index": _integer(stream["index"], 0),
        "codec_type": stream["codec_type"],
        "codec": _name(stream["codec_name"]),
        "time_base": base,
        "start_pts": start,
        "duration_ts": length,
        "duration_seconds": str(length * tick),
    }
    return info, start * tick, (start + length) * tick


def _parse(data: dict[str, Any], tracks: Tracks) -> dict[str, Any]:
    roles = {number: role for role, number in asdict(tracks).items()}
    if set(roles) != {1, 2, 3, 4} or any(type(n) is not int for n in roles):
        raise ProbeError("Проверьте назначение четырёх аудиодорожек в tracks.")

    streams = data["streams"]
    if not isinstance(streams, list) or not all(isinstance(s, dict) for s in streams):
        raise ValueError
    ordered = sorted(streams, key=lambda s: _integer(s["index"], 0))
    if len({_integer(s["index"]) for s in ordered}) != len(ordered):
        raise ProbeError("FFprobe вернул повторяющиеся индексы потоков.")
    videos = [
        s for s in ordered if s["codec_type"] == "video"
        and not _integer(s.get("disposition", {}).get("attached_pic", 0), 0)
    ]
    audio = [s for s in ordered if s["codec_type"] == "audio"]
    if len(videos) != 1:
        raise ProbeError(f"Ожидался один видеопоток без обложек. Найдено {len(videos)}.")
    if len(audio) != 4:
        raise ProbeError(f"Ожидалось четыре аудиопотока. Найдено {len(audio)}.")

    source = videos[0]
    video, start, end = _clock(source)
    video.update(
        width=_integer(source["width"], 1),
        height=_integer(source["height"], 1),
        avg_frame_rate=_positive(source["avg_frame_rate"]),
        r_frame_rate=_positive(source["r_frame_rate"]),
    )
    channels = []
    for obs, stream in enumerate(audio, 1):
        info, first, last = _clock(stream)
        info.update(
            obs=obs,
            role=roles[obs],
            channels=_integer(stream["channels"], 1),
            sample_rate=_integer(stream["sample_rate"], 1),
            start_offset_ms=float((first - start) * 1000),
            end_offset_ms=float((last - end) * 1000),
        )
        channels.append(info)
    return {
        "format": _name(data["format"]["format_name"]),
        "duration": _positive(data["format"]["duration"]),
        "video": video,
        "audio": channels,
    }


def probe(path: Path, tracks: Tracks) -> dict[str, Any]:
    """Return exact PTS and clock metadata. Offsets measure boundaries, not drift."""
    try:
        if not path.is_file():
            raise ProbeError("Исходный файл недоступен.")
        source = path.absolute()
    except (OSError, ValueError):
        raise ProbeError("Не удалось проверить исходный файл.") from None
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error", "-protocol_whitelist", "file",
                "-show_format", "-show_streams", "-of", "json", str(source),
            ],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=60, check=True,
        )
    except subprocess.TimeoutExpired:
        raise ProbeError("FFprobe не ответил за 60 секунд.") from None
    except subprocess.CalledProcessError:
        raise ProbeError("FFprobe не смог прочитать исходный файл.") from None
    except OSError:
        raise ProbeError("Не удалось запустить FFprobe. Проверьте PATH.") from None
    try:
        return _parse(json.loads(result.stdout), tracks)
    except (KeyError, ValueError, TypeError, AttributeError, ArithmeticError, RecursionError):
        raise ProbeError(
            "Данные FFprobe неполны или некорректны. Проверьте потоки и метки времени."
        ) from None
