"""Re-rank an existing review on a single recording without changing its IDs."""
from collections import defaultdict
from math import isfinite
from statistics import mean

from app.laugh_context import trusted
from app.scoring import VOICES

VERSION = "reaction-profile-v2"


def signals(scene: dict, events: list[dict], confident: float) -> tuple[int, int, bool]:
    a, b = scene["start"], scene["end"]
    if not 0 <= a < b or not isfinite(b) or b - a > 120 or not 0 < confident <= 1:
        raise ValueError("Invalid scene or laughter threshold")
    peaks: dict[float, bool] = {}
    for e in events:
        if (e["role"] not in VOICES or e["category"] != "laughter"
                or e.get("feedback") in ("rejected", "uncertain") or not a <= e["peak"] < b):
            continue
        strong = trusted(e, confident)
        if strong or e.get("tier") == "candidate":
            peaks[e["peak"]] = strong or peaks.get(e["peak"], False)
    return min(2, sum(peaks.values())), min(2, len(peaks)), b - a >= 30


def rerank(scenes: list[dict], events: list[dict], reviews: list[dict],
           confident: float) -> list[dict]:
    """Use smoothed rating differences, with a smaller effect for weaker evidence."""
    if len(scenes) != len(reviews):
        raise ValueError("Review and scene counts differ")
    profile = defaultdict(list)
    ratings = []
    pending = []
    for position, (scene, review) in enumerate(zip(scenes, reviews), 1):
        if any(scene[k] != review[k] for k in ("start", "end")):
            raise ValueError("Review timestamps differ")
        key = signals(scene, events, confident)
        score = review["rating"]
        if score is None:
            pending.append((position, scene, key))
            continue
        if type(score) is not int or not 1 <= score <= 10:
            raise ValueError("Invalid rating")
        ratings.append(score)
        for feature in enumerate(key):
            profile[feature].append(score)
    center = mean(ratings) if ratings else 0
    result = []
    for position, scene, key in pending:
        adjustment = 0.
        for feature, weight in zip(enumerate(key), (12, 8, 3)):
            values = profile[feature]
            adjustment += weight * sum(x - center for x in values) / (8 + len(values))
        if not isfinite(scene["score"]):
            raise ValueError("Invalid scene score")
        result.append(dict(scene, position=position, signals=key,
                           priority=round(scene["score"] + adjustment, 3)))
    return sorted(result, key=lambda x: (-x["priority"], x["position"]))
