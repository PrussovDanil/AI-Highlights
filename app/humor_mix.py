"""Offline humor-pair experiment and optional pointers to earlier dialogue."""
import re
from bisect import bisect_left
from collections import Counter, defaultdict
from itertools import combinations
from math import isfinite
from statistics import mean

from app.humor_feedback import TYPES
from app.humor_context import CREDIT
from app.laugh_context import COMMON
from app.scoring import VOICES


def pair_weights(rows: list[dict]) -> dict[tuple[str, str], float]:
    """Shrink category pair means toward the tagged training-set mean."""
    values = []
    pairs = defaultdict(list)
    for row in rows:
        tags = row["tags"]
        if not tags:
            continue
        if (not set(tags) <= TYPES.keys() or len(set(tags)) != len(tags)
                or any(type(row[k]) is not int or not 1 <= row[k] <= 10 for k in ("humor", "edit"))):
            raise ValueError("Invalid rating or tag")
        value = (row["humor"] + row["edit"]) / 2
        values.append(value)
        for pair in combinations(sorted(tags), 2):
            pairs[pair].append(value)
    return {k: (mean(v)-mean(values))*len(v)/(len(v)+5)
            for k, v in pairs.items() if len(v) >= 3}


def bonus(scores: dict[str, float], weights: dict[tuple[str, str], float]) -> float:
    """Category scores are regression estimates, not calibrated probabilities."""
    if not all(map(isfinite, scores.values())):
        raise ValueError("Nonfinite score")
    def strength(k: str) -> float:
        return max(0., min(1., scores.get(k, 0.)))
    return sum(w*strength(a)*strength(b) for (a, b), w in weights.items())


def diversify(order: list[int], rows: list[dict], limit: int = 20) -> list[int]:
    """Reserve two slots for different predicted topics from the next page."""
    if limit < 3 or sorted(order) != list(range(len(rows))):
        raise ValueError("Invalid order")
    if len(order) <= limit:
        return order.copy()
    kept = order[:limit-2]
    remaining = order[limit-2:]
    def topic(i: int) -> str:
        scores = rows[i]["types"]
        return max(scores, key=scores.get)
    counts = Counter(topic(i) for i in kept)
    for _ in range(2):
        pool = [i for i in remaining[:limit] if all(
            abs(rows[i]["start"]-rows[j]["start"]) >= 45 for j in kept)]
        pick = min(pool, key=lambda i: counts[topic(i)]) if pool else remaining[0]
        remaining.remove(pick)
        kept.append(pick)
        counts[topic(pick)] += 1
    return kept + remaining


def _terms(text: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[а-яa-z]{5,}", text.lower().replace("ё", "е"))
            if w not in COMMON and w not in {"могут", "понимаю", "происходит"}}


def callbacks(scenes: list[dict], lines: list[dict]) -> list[dict | None]:
    """Only propose source pointers. Never change scene boundaries."""
    speech = sorted((r for r in lines if r["role"] in VOICES and not r.get("review")
                     and not CREDIT.fullmatch(r["text"].strip())),
                    key=lambda r: r["start"])
    times = [r["start"] for r in speech]
    words = [_terms(r["text"]) for r in speech]
    freq = Counter(w for terms in words for w in terms)
    result = []
    for scene in scenes:
        a, b = scene["start"], scene["end"]
        if not 0 <= a < b or not isfinite(b):
            raise ValueError("Invalid scene")
        best = None
        for i in range(bisect_left(times, a-180), bisect_left(times, a-30)):
            if speech[i]["end"] > a-30:
                continue
            for j in range(bisect_left(times, a), bisect_left(times, b)):
                shared = [w for w in words[i] & words[j] if freq[w] <= max(3, len(speech)*.005)]
                if len(shared) < 2:
                    continue
                score = sum(1 / freq[w] for w in sorted(shared))
                if best is None or score > best["score"]:
                    best = dict(earlier=times[i], response=times[j], score=score)
        result.append(best)
    return result
