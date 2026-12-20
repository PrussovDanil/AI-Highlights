"""Context cues and a fixed rank combination for an independent recording."""
from math import isfinite

from app.backwards import backwards
from app.scoring import VOICES


def context_features(scene: dict, lines: list[dict], events: list[dict],
                     confident: float) -> list[float]:
    links = backwards(scene, lines, events, confident)
    peak = scene["peak"]
    a, b = scene["start"], scene["end"]
    if not a <= peak < b:
        raise ValueError("Peak outside scene")
    turns = [s for s in lines if s["role"] in VOICES and not s.get("review")
             and a <= s["start"] < b and s["text"].strip()]
    before = [s for s in turns if s["start"] < peak]
    after = [s for s in turns if s["start"] >= peak]
    return [float(any(r["setup"] for r in links)),
            float(any(r["answer"] and r["track"] != r["answer"]["role"] for r in links)),
            min(15., peak-min((s["start"] for s in before), default=peak)),
            min(8., max((min(b, s["end"]) for s in after), default=peak)-peak),
            float(any(s["end"] > b or s["start"]-a < .25 for s in turns))]


def midranks(scores: list[float]) -> list[float]:
    """Zero-based descending ranks. Equal scores share their mean position."""
    if not all(map(isfinite, scores)):
        raise ValueError("Invalid score")
    order = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
    result = [0.] * len(order)
    start = 0
    while start < len(order):
        end = start + 1
        while end < len(order) and scores[order[start]] == scores[order[end]]:
            end += 1
        for i in order[start:end]:
            result[i] = (start + end - 1) / 2
        start = end
    return result


def joint_order(baseline: list[float], edit: list[float], limit: int = 10,
                *, legacy: bool = False) -> list[int]:
    """Promote joint top picks, then minimize rank sum. Resolve ties by source order."""
    n = len(baseline)
    if (not 1 <= limit <= n or len(edit) != n
            or not all(map(isfinite, baseline + edit))):
        raise ValueError("Invalid ranking inputs")
    if legacy:  # Reproduce frozen comparisons from before tied ranks were shared.
        a, b = [{i: j for j, i in enumerate(sorted(range(n), key=lambda i: -scores[i]))}
                for scores in (baseline, edit)]
    else:
        a, b = midranks(baseline), midranks(edit)
    return sorted(range(n), key=lambda i: (max(a[i], b[i]) >= limit, a[i]+b[i], i))
