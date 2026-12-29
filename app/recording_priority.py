"""One clock for transcript proposals, acoustic events and visual changes."""
from collections.abc import Sequence
from math import isfinite

from app.edit_classifier import predict_edits


def dialogue_windows(lines: list[dict], terms: dict[str, str]) -> dict[int, dict]:
    speech = sorted((s["start"], "A1" if s["role"] == "microphone" else "A2", s["text"])
                    for s in lines if s["role"] in ("microphone", "discord")
                    and not s["review"] and s["text"].strip())
    result = {}
    for minute in sorted({int(t // 60) * 60 for t, _, _ in speech}):
        block = [line for line in speech if minute - 15 <= line[0] < minute + 66]
        numbered = [[i, *line] for i, line in enumerate(block, 1)]
        text = " ".join(row[2] for row in block).lower()
        result[minute] = dict(lines=numbered, target=[i for i, t, *_ in numbered
                              if minute <= t < minute + 60],
                              terms={k: v for k, v in terms.items() if k.lower() in text})
    return result


def features(scene: dict, marks: Sequence[tuple[float, bool]]) -> tuple[list[float], bool]:
    flags = [confirmed for at, confirmed in marks if scene["start"] <= at < scene["end"]]
    signals = [float(scene["scores"].get(key, 0)) for key in "ABC"]
    return [*signals, float(bool(flags))], any(flags)


def prioritize(scenes: list[dict], marks: Sequence[tuple[float, bool]],
               training: list[list[float]], labels: list[bool], bonus: float = .05) -> list[dict]:
    """Return all candidates. A positive verification adds at most one bonus."""
    if not 0 <= bonus <= 1 or any(not isfinite(t) or type(flag) is not bool for t, flag in marks):
        raise ValueError("Invalid dialogue evidence")
    for x in scenes:
        if not 0 <= x["start"] <= x["peak"] < x["end"] <= x["start"] + 120:
            raise ValueError("Invalid scene interval")
    inputs = [features(x, marks) for x in scenes]
    scores = predict_edits(training, labels, [row for row, _ in inputs])
    result = [dict(x, base=score, confirmed=flag, priority=score + bonus * flag)
              for x, score, (_, flag) in zip(scenes, scores, inputs, strict=True)]
    return sorted(result, key=lambda x: (-x["priority"], x["start"]))


def review_batch(ranked: list[dict], limit: int = 20) -> list[dict]:
    """Keep full ranking separate from the compact human review queue."""
    if not 1 <= limit <= 20:
        raise ValueError("Expected a review page of 1 to 20 items")
    page: list[dict] = []
    for x in ranked:
        if all(x["end"] <= y["start"] or y["end"] <= x["start"] for y in page):
            page.append(x)
            if len(page) == limit:
                break
    return page


def game_floor(levels: Sequence[float]) -> float:
    """85th percentile of active second medians, bounded for silence and loud games."""
    import numpy as np
    values = np.asarray(levels, dtype=float)
    if values.ndim != 1 or not np.isfinite(values).all():
        raise ValueError("Invalid game levels")
    active = values[values > -80]
    if len(active) < 30:
        return -32.0
    return float(np.clip(np.percentile(active, 85), -60, -32))


def game_peaks(events: list[dict], motion: list[float], db: list[float], *,
               adaptive: bool = False) -> list[dict]:
    """Detect coincident changes in 10 Hz movement and game loudness."""
    import numpy as np

    if abs(len(motion) - len(db)) > 1:
        raise ValueError("Motion and sound durations differ")
    n = min(len(motion),len(db))//10
    m,a = [np.median(np.array(v[:n*10]).reshape(n,10),axis=1) for v in (motion,db)]
    floor = game_floor(a) if adaptive else -32.0
    background = max(-80.0, floor - 23)
    sounds = np.zeros(n, dtype=int)
    for e in events:
        if e['role']=='game' and e['category'] in ('gunfire','explosion','impact') and 0<=e['peak']<n:
            sounds[int(e['peak'])] += 1
    out = []
    for t in range(20,n-18):
        if not sounds[t-1:t+2].any():
            continue
        peak = slice(t-1,t+2)
        if m[peak].mean()<19 or a[peak].mean() < floor:
            continue
        before,after = slice(t-10,t-4),slice(t+3,t+8)
        if min(m[before].mean(),m[after].mean())<3 or min(a[before].mean(),a[after].mean()) < background:
            continue
        dm = m[peak].mean()-max(m[before].mean(),m[after].mean())
        da = a[peak].mean()-max(a[before].mean(),a[after].mean())
        if dm < 4 or da < 3:
            continue
        out.append(dict(peak=t, score=round(float(min(dm / 8, da / 6)), 4)))
    return out
