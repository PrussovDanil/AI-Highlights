"""Read contiguous speech windows on the source video's clock."""

from __future__ import annotations

import json
import wave
from fractions import Fraction
from math import ceil
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.audio import RATE
from app.settings import Tracks

if TYPE_CHECKING:
    import numpy as np

SPEECH_ROLES = ("microphone", "discord")


class SpeechInputError(ValueError):
    """Invalid local audio data, without raw source paths or metadata."""


def _integer(value: object) -> int:
    if type(value) is not int:
        raise ValueError
    return value


def _clock(stream: dict[str, Any]) -> Fraction:
    base = Fraction(stream["time_base"])
    if base <= 0:
        raise ValueError
    return _integer(stream["start_pts"]) * base


def _read_track(
    folder: Path, track: dict[str, Any], origin: Fraction, start: int, seconds: int
) -> tuple[Fraction, np.ndarray]:
    import numpy as np

    offset = _clock(track) - origin
    first = max(0, ceil((start - offset) * RATE))
    stop = ceil((start + seconds - offset) * RATE)
    # A sample on the right boundary belongs only to the following window.
    cursor = 0
    blocks = []
    for index, chunk in enumerate(track["chunks"]):
        count = _integer(chunk["samples"])
        name = f"{track['role']}-{index:05d}.wav"
        if (
            chunk["file"] != name or count <= 0 or _integer(chunk["start_sample"]) != cursor
            or Fraction(chunk["start_seconds"]) != offset + Fraction(cursor, RATE)
            or Fraction(chunk["end_seconds"]) != offset + Fraction(cursor + count, RATE)
        ):
            raise SpeechInputError("Нарушена последовательность частей или меток времени.")
        left, right = max(first, cursor), min(stop, cursor + count)
        if right > left:
            path = folder / name
            if path.is_symlink() or path.resolve(strict=True).parent != folder:
                raise SpeechInputError("Ожидался локальный WAV в папке карты.")
            with wave.open(str(path), "rb") as stream:
                if stream.getparams()[:4] != (1, 2, RATE, count):
                    raise SpeechInputError("Параметры WAV отличаются от карты частей.")
                stream.setpos(left - cursor)
                data = stream.readframes(right - left)
                if len(data) != 2 * (right - left):
                    raise SpeechInputError("Неполный аудиофрагмент.")
                blocks.append(np.frombuffer(data, dtype="<i2"))
        cursor += count

    if not cursor or cursor != round(Fraction(track["duration_seconds"]) * RATE):
        raise SpeechInputError("Длительность дорожки не совпадает с картой частей.")
    if not blocks:
        return Fraction(start), np.empty(0, dtype=np.float32)
    audio = np.concatenate(blocks, dtype=np.float32)
    audio *= 1 / 32768
    return offset + Fraction(first, RATE), audio


def load_window(
    manifest: Path, tracks: Tracks, start: int, seconds: int, *, include_game: bool = False
) -> dict[str, tuple[Fraction, np.ndarray]]:
    """Return (first sample time, mono float32) for each role in [start, start+seconds).

    Empty intersections use the requested start time and a zero-length array.
    """
    if type(start) is not int or type(seconds) is not int or start < 0 or seconds <= 0:
        raise SpeechInputError("Нужны целые секунды, начало от нуля и положительная длина.")
    try:
        if str(manifest).startswith("\\\\") or manifest.is_symlink():
            raise SpeechInputError("Выберите локальную карту частей.")
        folder = manifest.parent.resolve(strict=True)
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
        if (
            _integer(data["sample_rate"]) != RATE or _integer(data["channels"]) != 1
            or data["format"] != "pcm_s16le"
        ):
            raise SpeechInputError("Ожидался моно PCM 16 бит, 16 кГц.")
        origin = _clock(data["video"])
        rows = data["tracks"]
        by_role = {row["role"]: row for row in rows}
        roles = (*SPEECH_ROLES, "game") if include_game else SPEECH_ROLES
        if len(by_role) != len(rows) or not set(roles) <= by_role.keys():
            raise SpeechInputError("В карте нет всех необходимых дорожек.")
        for role in roles:
            if _integer(by_role[role]["obs"]) != getattr(tracks, role):
                raise SpeechInputError("Назначение дорожек изменилось. Обновите карту частей.")
        return {
            role: _read_track(folder, by_role[role], origin, start, seconds)
            for role in roles
        }
    except SpeechInputError:
        raise
    except ImportError:
        raise SpeechInputError("Для чтения аудио установите NumPy.") from None
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError, RecursionError,
            EOFError, wave.Error, RuntimeError):
        raise SpeechInputError("Проверьте локальную карту частей и доступность WAV.") from None
