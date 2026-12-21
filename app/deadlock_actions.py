"""Optional high-resolution HUD pass. Standard 16:9 layout, four ability slots."""
import math
from pathlib import Path
import subprocess

import numpy as np

from app.video_motion import FPS, FRAMES

CENTERS = ((551, 680), (610, 670), (669, 670), (729, 680))


def sample(source: Path, start: float, frames: int = FRAMES) -> np.ndarray:
    if not math.isfinite(start) or start < 0 or frames not in (1, FRAMES):
        raise ValueError("Invalid HUD window")
    raw = subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1",
        "-ss", str(start), "-i", str(source), "-an", "-filter_threads", "1",
        "-vf", f"fps={FPS},scale=1280:720,format=gray", "-frames:v", str(frames),
        "-threads", "1", "-f", "rawvideo", "pipe:1"], timeout=60)
    return np.frombuffer(raw, np.uint8).reshape(frames, 720, 1280)


def name_mask(frame: np.ndarray, row: int) -> np.ndarray | None:
    if not 1 <= row <= 5:
        raise ValueError("Invalid feed row")
    y = 146+round((row-1)*80/3)
    label = frame[y-6:y+6, 52:90]
    if np.median(label) < 190:
        return None
    ink = label < 146
    return ink if 30 <= ink.sum() <= 175 else None


def _credit(frames: np.ndarray, row: int, reference: np.ndarray) -> str:
    votes = []
    for frame in frames:
        ink = name_mask(frame, row)
        if ink is None:
            continue
        score = max((shift & reference).sum() / (shift | reference).sum()
                    for shift in (np.roll(ink, dy, axis=0) for dy in (-1, 0, 1)))
        votes.append("player" if score >= .68 else "ally" if score < .43 else "unknown")
    return votes[0] if len(votes) >= 2 and len(set(votes)) == 1 else "unknown"


def cooldowns(frames: np.ndarray, start: float, onset: float) -> list[dict]:
    """Require a lit icon, darkening and a stable then changing numeric overlay."""
    if frames.shape != (FRAMES, 720, 1280) or not 0 <= start <= onset < start+FRAMES/FPS:
        raise ValueError("Invalid HUD frames")
    results = []
    for slot, (x, y) in enumerate(CENTERS, 1):
        icon = frames[:, y-16:y+16, x-16:x+16]
        light = (icon > 165).sum(axis=(1, 2))
        digits = icon[:, 10:22, 6:26] > 175
        white = digits.sum(axis=(1, 2))
        timer = (light < 285) & (white >= 19) & (white <= 155)
        for i in range(2, FRAMES-5):
            # One dark animation frame can separate the icon and first number.
            end = i-1 if light[i-1] < 15 else i
            if end < 2 or not (light[end-2:end] > 460).all() or not timer[i:i+6].all():
                continue
            delta = (digits[i+1:i+6] != digits[i:i+5]).sum(axis=(1, 2))
            if delta.max() < 20 or (delta < 14).sum() < 2:
                continue
            at = start+i/FPS
            results.append(dict(slot=slot, at=at, lead_seconds=round(onset-at, 3),
                                event="cooldown_start", cast_confirmed=False))
    return sorted(results, key=lambda s: s["at"])


def enrich(visual: dict, frames: np.ndarray, onset: float, reference: np.ndarray | None) -> None:
    start = visual["start"]
    visual["abilities"] = cooldowns(frames, start, onset)
    panel = visual["respawn"]
    if panel["state"] == "already_visible":
        visual["abilities"] = []
    elif panel["at"] is not None:
        visual["abilities"] = [a for a in visual["abilities"] if a["at"] < panel["at"]]
    if reference is None:
        return
    for kill in visual["team_kills"]:
        row = kill.get("feed_row")
        if row:
            i = round((kill["at"]-start)*FPS)
            kill["player_credit"] = _credit(frames[i+1:i+3], row, reference)
