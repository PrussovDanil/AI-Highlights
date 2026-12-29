"""Check which of two OBS inputs carries continuous stereo game audio."""
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from math import isfinite
from pathlib import Path
import subprocess

from app.settings import Tracks


@dataclass(frozen=True)
class Evidence:
    active: float
    stereo: float


def measure(raw: bytes) -> Evidence:
    """Fraction of 100 ms bins with sound and with a significant side signal."""
    import numpy as np
    if len(raw) % 4 or abs(len(raw) - 8 * 16000 * 4) > 1600 * 4:
        raise ValueError("Incomplete stereo sample")
    bins = len(raw) // 6400
    pcm = np.frombuffer(raw, dtype="<i2", count=bins * 3200).astype(float).reshape(bins, 1600, 2) / 32768
    power = (pcm ** 2).mean(axis=(1, 2))
    side = (((pcm[:, :, 0] - pcm[:, :, 1]) / 2) ** 2).mean(axis=1)
    active = power > 1e-8
    return Evidence(float(active.mean()), float((active & (side > .01 * power)).mean()))


def infer(tracks: Tracks, samples: dict[int, Sequence[Evidence]]) -> Tracks:
    """Only exchange game and chat. Never guess from file name or bitrate."""
    pair = (tracks.game, tracks.discord)
    if (len({*pair, tracks.microphone, tracks.other}) != 4 or set(samples) != set(pair)
            or len(samples[pair[0]]) != len(samples[pair[1]]) or len(samples[pair[0]]) < 3):
        raise ValueError("Missing independent track samples")
    for series in samples.values():
        if any(not 0 <= s.stereo <= s.active <= 1 for s in series):
            raise ValueError("Invalid track statistics")
    for game, chat in (pair, pair[::-1]):
        votes = sum(g.active >= .6 and g.stereo >= .25 and c.stereo <= .05
                    for g, c in zip(samples[game], samples[chat], strict=True))
        # A short stereo transient in voice chat may abstain, but a game-like
        # stereo interval on both tracks makes the assignment ambiguous.
        if votes * 3 >= 2 * len(samples[game]) and max(s.stereo for s in samples[chat]) < .25:
            return replace(tracks, game=game, discord=chat)
    raise ValueError("Не удалось отличить игру от голосового чата. Проверьте дорожки вручную.")


def probe(path: Path, duration: float, tracks: Tracks,
          checkpoint: Callable[[], None]) -> dict[int, list[Evidence]]:
    if not isfinite(duration) or duration < 60:
        raise ValueError("Recording too short for distributed checks")
    result: dict[int, list[Evidence]] = {tracks.game: [], tracks.discord: []}
    for fraction in (.1, .3, .5, .7, .9):
        for index, samples in result.items():
            checkpoint()
            raw = subprocess.check_output([
                "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1",
                "-ss", str(round(duration * fraction - 4, 3)), "-protocol_whitelist", "file",
                "-i", str(path), "-map", f"0:{index}", "-t", "8", "-filter_threads", "1",
                "-ac", "2", "-ar", "16000", "-f", "s16le", "-"], timeout=30)
            samples.append(measure(raw))
    return result
