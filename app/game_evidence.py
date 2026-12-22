"""Time-aligned visual clues and game-only YAMNet patch scores."""
from math import isfinite

from app.sounds import GAME, HOP, RATE, WIDTH

HALF = WIDTH / (2*RATE)
MIN_SCORE = .5
DESCRIPTIONS = {
    "turn": "резкая смена направления камеры",
    "pursuit": "возможная погоня за движущейся целью",
    "orbit": "возможное движение вокруг цели",
    "fire": "вспышки у оружия без подтверждения звуком",
}


def gunfire_bands(scores, *, role: str, audio_start: float, video_start: float) -> list[dict]:
    """Convert YAMNet output from the configured game role to video-window time."""
    if (role != "game" or not isfinite(audio_start) or not isfinite(video_start)
            or len(scores.shape) != 2 or scores.shape[1] != 521):
        raise ValueError("Expected game channel and YAMNet scores")
    result = []
    for i, row in enumerate(scores):
        values = [float(row[j]) for j in GAME["gunfire"]]
        if not all(0 <= v <= 1 for v in values):
            raise ValueError("Invalid score")
        t = float(audio_start) + i*HOP/RATE + HALF - video_start
        result.append(dict(at=round(t, 5), score=max(values)))
    return result


def describe(events: list[dict], bands: list[dict], onset: float, duration: float) -> list[dict]:
    """All input times in the same video window. Output relative to laughter."""
    if not 0 <= onset <= duration or not isfinite(duration):
        raise ValueError("Invalid window")
    shots = []
    for b in bands:
        if not isfinite(b["at"]) or not 0 <= b["score"] <= 1:
            raise ValueError("Invalid game audio patch")
        if b["score"] >= MIN_SCORE and 0 <= b["at"] <= duration:
            shots.append(b["at"])
    result = []
    for e in events:
        a, b = e["start"], e["end"]
        if not 0 <= a < b <= duration or e["kind"] not in DESCRIPTIONS:
            raise ValueError("Invalid movement")
        text = DESCRIPTIONS[e["kind"]]
        if e["kind"] == "fire":
            if any(not a <= f <= b for f in e["flashes"]):
                raise ValueError("Flash outside movement")
            if any(abs(t-f) <= HALF for t in shots for f in e["flashes"]):
                text = "вспышка совпала со звуком стрельбы, стрелок неизвестен"
        result.append(dict(start=round(a-onset, 2), end=round(b-onset, 2), signal=text))
    spans = []
    for t in sorted(shots):
        if spans and t-HALF <= spans[-1][1]+1e-6:
            spans[-1][1] = t+HALF
        else:
            spans.append([t-HALF, t+HALF])
    for a, b in spans:
        result.append(dict(start=round(max(0., a)-onset, 2), end=round(min(duration, b)-onset, 2),
                           signal="вероятный звук стрельбы в игре"))
    return sorted(result, key=lambda r: r["start"])
