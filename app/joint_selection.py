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


def joint_order(baseline: list[float], edit: list[float], limit: int = 10) -> list[int]:
    """Promote joint top picks, then minimize rank sum. Resolve ties by source order."""
    n = len(baseline)
    if (not 1 <= limit <= n or len(edit) != n
            or not all(map(isfinite, baseline + edit))):
        raise ValueError("Invalid ranking inputs")
    ranks = [{i: j for j, i in enumerate(sorted(range(n), key=lambda i: -scores[i]))}
             for scores in (baseline, edit)]
    a, b = ranks
    return sorted(range(n), key=lambda i: (max(a[i], b[i]) >= limit, a[i]+b[i], i))
