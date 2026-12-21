"""Blind, deduplicated review of two top tens from a common candidate pool."""
from math import isfinite
from random import Random
from statistics import mean


def draw(scenes: list[dict], predicted: list[float], seed: int) -> list[dict]:
    """Freeze both ranks before collecting ratings. Extras do not affect top tens."""
    if len(scenes) < 20 or len(predicted) != len(scenes):
        raise ValueError("Need at least 20 aligned candidates")
    end = 0.
    for row, value in sorted(zip(scenes, predicted), key=lambda pair: pair[0]["start"]):
        if (not end <= row["start"] <= row["peak"] < row["end"] <= row["start"] + 120
                or not all(map(isfinite, [row["end"], row["score"], value]))):
            raise ValueError("Invalid or overlapping scenes")
        end = row["end"]
    orders = [sorted(range(len(scenes)), key=lambda i: (-scores[i], scenes[i]["start"]))
              for scores in ([r["score"] for r in scenes], predicted)]
    ranks = [{i: n for n, i in enumerate(order, 1)} for order in orders]
    rng = Random(seed)
    first = rng.randrange(2)
    selected = list(dict.fromkeys(orders[0][:10] + orders[1][:10]))
    while len(selected) < 20:
        selected.append(next(i for i in orders[first] if i not in selected))
        first = 1-first
    rng.shuffle(selected)
    return [dict(index=i, baseline=ranks[0][i], personal=ranks[1][i],
                 start=scenes[i]["start"], end=scenes[i]["end"]) for i in selected]


def compare(key: list[dict], reviews: list[dict]) -> dict:
    """Compare only frozen top tens. Shared picks count for both."""
    if len(key) != 20 or len(reviews) != 20 or len({x["index"] for x in key}) != 20:
        raise ValueError("Expected the complete blind review")
    for x, r in zip(key, reviews):
        if any(x[k] != r[k] for k in ("start", "end")):
            raise ValueError("Mismatched scene")
    result = {}
    for name in ("baseline", "personal"):
        top = [r for x, r in zip(key, reviews) if x[name] <= 10]
        if sorted(x[name] for x in key if x[name] <= 10) != list(range(1, 11)):
            raise ValueError("Invalid ranks")
        result[name] = {}
        for field in ("edit", "humor"):
            scores = [r[field] for r in top]
            if any(type(s) is not int or not 1 <= s <= 10 for s in scores):
                raise ValueError("Missing or invalid rating")
            result[name][field] = dict(average=mean(scores), hits=sum(s >= 6 for s in scores))
            if field == "edit":
                result[name][field]["reserve"] = scores.count(5)
    return result
