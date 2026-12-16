"""Locate speech-free windows on the source clock for visual review."""
import math
import subprocess
from bisect import bisect_left
from fractions import Fraction
from pathlib import Path

import numpy as np

from app.audio import RATE
from app.humor_context import _time
from app.scoring import VOICES
from app.settings import Laughter, Runtime

SECONDS = 8
FPS = 4
WIDTH, HEIGHT = 128, 72


def silent_windows(tracks: dict, events: list[dict], limits: Laughter) -> list[float]:
    """Require continuous VAD coverage on both voices. Keep one second of margin."""
    if not 0 <= limits.candidate <= limits.confident <= 1:
        raise ValueError("Неверные пороги.")
    blocked = []
    coverage = set()
    for role in sorted(VOICES):
        track = tracks.get(role)
        if not track or track.get("status") not in ("speech", "no_speech"):
            raise ValueError("Нет подтверждённого отчёта VAD на обеих дорожках.")
        start = _time(float(Fraction(track["origin_seconds"])))
        samples = track["samples"]
        if type(samples) is not int or samples <= 0:
            raise ValueError("Нет покрытия.")
        end = start + samples / RATE
        coverage.add((start, end))
        for span in track["vad"]:
            a, b = span["start"], span["end"]
            if type(a) is not int or type(b) is not int or not 0 <= a < b <= samples:
                raise ValueError("Недопустимые границы VAD.")
            blocked.append((start + a / RATE, start + b / RATE))
        for span in track["segments"] + track["unrecognized"]:
            blocked.append((_time(span["start"]), _time(span["end"])))
    if len(coverage) != 1:
        raise ValueError("Покрытие дорожек различается.")
    for e in events:
        if e["role"] in VOICES and (e["category"] != "laughter"
                                    or _time(e["score"]) >= limits.candidate):
            blocked.append((_time(e["start"]), _time(e["end"])))
    starts = []
    cursor = start + 1
    for a, b in sorted(blocked) + [(end, end)]:
        if b < a:
            raise ValueError("Перевёрнутый интервал.")
        while cursor + SECONDS <= min(a, end) - 1:
            starts.append(cursor)
            cursor += SECONDS
        cursor = max(cursor, b + 1)
    return starts


def sample_frames(source: Path, start: float) -> np.ndarray:
    """Decode one small greyscale sample in memory. No audio or files written."""
    args = ["ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file",
            "-threads", "1", "-filter_threads", "1", "-ss", f"{_time(start):.6f}",
            "-i", str(source), "-map", "0:v:0", "-an", "-frames:v", str(SECONDS*FPS),
            "-vf", f"fps={FPS},scale={WIDTH}:{HEIGHT}:flags=area,format=gray",
            "-f", "rawvideo", "pipe:1"]
    data = subprocess.run(args, capture_output=True, check=True, timeout=30).stdout
    if len(data) != SECONDS * FPS * HEIGHT * WIDTH:
        raise ValueError("Неполная последовательность кадров.")
    return np.frombuffer(data, dtype=np.uint8).reshape(-1, HEIGHT, WIDTH)


def _shift(before: np.ndarray, after: np.ndarray) -> tuple[int, int]:
    """Only accept translation that explains most of the central image change."""
    target = after[16:-16:2, 24:-24:2]
    base = np.abs(target - before[16:-16:2, 24:-24:2]).mean()
    if base < 6:
        return 0, 0
    best, shift = base * .62, (0, 0)
    for y in range(-12, 13, 2):
        for x in range(-16, 17, 2):
            patch = before[16+y:HEIGHT-16+y:2, 24+x:WIDTH-24+x:2]
            error = np.abs(target - patch).mean()
            if error < best:
                best, shift = error, (x, y)
    return shift


def visual_turns(frames: np.ndarray, start: float) -> list[dict]:
    """Find changes of motion. Labels are review hints, not action recognition."""
    _time(start)
    if frames.dtype != np.uint8 or frames.shape != (SECONDS*FPS, HEIGHT, WIDTH):
        raise ValueError("Нужны восемь секунд одноканальных кадров.")
    data = frames.astype(np.float32)
    # A small moving panel on an otherwise unchanged screen is often a menu.
    variation = data.std(axis=0)
    if (variation > 12).mean() < .40:
        return []
    crop = data[:, 9:-9, 12:-12]
    delta = np.abs(np.diff(crop, axis=0))
    motion = np.mean(delta, axis=(1, 2))
    active = (motion >= 7) & ((delta > 12).mean(axis=(1, 2)) >= .18)
    if active.sum() < 5:
        return []
    shifts = [_shift(data[i], data[i+1]) if flag else (0, 0)
              for i, flag in enumerate(active)]
    candidates = []
    for i in range(4, len(motion)-4):
        before = float(np.median(motion[i-4:i]))
        after = float(np.median(motion[i+1:i+5]))
        if i >= 6 and active[i-6:i].sum() >= 5 and before >= 12 and after < min(6, before*.25):
            candidates.append((before-after, i, "stop"))
        # A short burst surrounded by slower movement, not a single cut.
        burst = float(np.median(motion[i-1:i+2]))
        baseline = max(float(np.median(motion[i-4:i-1])), float(np.median(motion[i+2:i+5])))
        if burst >= 24 and burst > baseline * 1.45 and active[i-1:i+2].all():
            candidates.append((burst-baseline, i, "burst"))
        if (before >= 8 and after >= 23 and after > before*1.6
                and active[i+1:i+5].all() and active[i-4:i].sum() >= 3):
            candidates.append((after-before, i, "surge"))
        x, y = shifts[i]
        for j in range(i+1, i+4):
            u, v = shifts[j]
            product = math.hypot(x, y)*math.hypot(u, v)
            if product >= 24 and x*u + y*v < -.8*product:
                candidates.append((math.sqrt(product), i, "reverse"))
                break
        if 1 <= active[i-4:i].sum() <= 3 and active[i:i+3].all():
            # An excursion and return should be closer than the middle frame.
            distance = float(np.abs(crop[i+3] - crop[i]).mean())
            if distance < 0.35 * motion[i] and motion[i] >= 18:
                candidates.append((float(motion[i])-distance, i, "return"))
    found = []
    for strength, index, kind in sorted(candidates, reverse=True):
        t = start + (index+1)/FPS
        if all(abs(t - x["peak"]) >= 2 for x in found):
            found.append(dict(peak=t, kind=kind, change=round(strength, 2)))
    return sorted(found, key=lambda x: x["peak"])


def activity_sample(starts: list[float], events: list[dict], limit: int) -> list[float]:
    """Prioritize game activity for sampling only, not for the editorial ranking."""
    if type(limit) is not int or limit < 1:
        raise ValueError("Нужен положительный размер выборки.")
    peaks = sorted(_time(e["peak"]) for e in events if e["role"] == "game")
    counts = {t: bisect_left(peaks, t+SECONDS) - bisect_left(peaks, t)
              for t in map(_time, starts)}
    selected = []
    for t in sorted(counts, key=lambda t: (-counts[t], t)):
        if counts[t] and all(abs(t-old) > 40 for old in selected):
            selected.append(t)
            if len(selected) == limit:
                break
    return selected


def scan_windows(source: Path, starts: list[float], runtime: Runtime) -> list[dict]:
    """Sequential gentle scan. Supply verified silent starts for this source only."""
    from app.resources import monitor

    if runtime.profile != "gentle":
        raise ValueError("Для просмотра кадров нужен профиль gentle.")
    selected = sorted({_time(t) for t in starts})
    result = []
    with monitor("gentle", runtime.gpu_index, before_model=True) as check:
        for t in selected:
            check()
            turns = visual_turns(sample_frames(source, t), t)
            if turns:
                result.append(dict(start=t, end=t+SECONDS, turns=turns))
    return result
