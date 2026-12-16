"""Rank candidates from one recording using explicitly linked local reviews."""

import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from statistics import mean

from app.laugh_context import priority_key, trusted
from app.scoring import REACTIONS, VOICES

VERSION = "personal-v1"
MIX_VERSION = "mixed-v1"


def history(database: Path, selections: list[Path]) -> list[dict]:
    """Only use review sets supplied for this source, never unrelated timecodes."""
    result = []
    seen = set()
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for path in selections:
            raw = path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if digest in seen:
                continue
            seen.add(digest)
            scores = dict(db.execute(
                "SELECT position, score FROM clip_ratings WHERE selection_sha256=?", (digest,)))
            if not scores:
                raise ValueError("Для этой подборки нет оценок.")
            for i, group in enumerate(json.loads(raw), 1):
                result.append(dict(start=group["start"], end=group["end"], rating=scores.get(i)))
    return result


def features(clip: dict, events: list[dict], confident: float) -> tuple[int, bool]:
    voices = [e for e in events if e["role"] in VOICES and e.get("feedback") != "rejected"
              and clip["start"] <= e["peak"] < clip["end"]]
    laughing = {e["role"] for e in voices
                if e["category"] == "laughter" and trusted(e, confident)}
    return len(laughing), any(e["category"] in REACTIONS for e in voices)


Profile = tuple[tuple[tuple[int, bool], int], ...]


def preference_profile(previous: list[dict], events: list[dict], confident: float) -> Profile:
    """Keep only feature/score pairs. Events and reviews must share a source clock."""
    return tuple((features(c, events, confident), c["rating"]) for c in previous
                 if c["rating"] is not None)


def rank(scenes: list[dict], events: list[dict], previous: list[dict],
         confident: float, *, transferred: Profile = ()) -> list[dict]:
    """Shrink feature means toward the review mean with five prior examples."""
    rated = transferred + preference_profile(previous, events, confident)
    center = mean(score for _, score in rated) if rated else 0
    result = []
    for scene in scenes:
        a, b = scene["start"], scene["end"]
        if not 0 <= a <= scene["peak"] < b or b - a > 120:
            raise ValueError("Недопустимые границы сцены.")
        if any(a < old["end"] and old["start"] < b for old in previous):
            continue
        values = features(scene, events, confident)
        bonus = 0.0
        for index, value in enumerate(values):
            matches = [score - center for key, score in rated if key[index] == value]
            bonus += 6 * sum(matches) / (5 + len(matches))
        adjustment = round(max(-10, min(10, bonus)), 3)
        result.append(dict(scene, laugh_tracks=values[0], reaction=values[1],
                           adjustment=adjustment, priority=round(scene["score"] + adjustment, 3)))
    return sorted(result, key=lambda c: priority_key(c, c["priority"]))


def choose(ranked: list[dict], count: int = 15, quiet: int = 3) -> list[dict]:
    """Reserve some slots for dialogue, then fill by priority without overlap."""
    if not 0 <= quiet <= count:
        raise ValueError("Проверьте размер подборки.")
    picks: list[dict] = []
    for pool, limit in (([c for c in ranked if not c["laugh_tracks"]], quiet), (ranked, count)):
        for c in pool:
            if len(picks) >= limit:
                break
            if all(c["end"] <= p["start"] or c["start"] >= p["end"] for p in picks):
                picks.append(c)
    return sorted(picks, key=lambda c: c["start"])


def quotas(count: int) -> tuple[int, int, int]:
    """Round by largest remainder, keeping the total unchanged."""
    if type(count) is not int or count < 1:
        raise ValueError("Размер подборки должен быть положительным целым числом.")
    parts = [divmod(count * percent, 100) for percent in (60, 25, 15)]
    slots = [n for n, _ in parts]
    for i in sorted(range(3), key=lambda i: -parts[i][1])[:count - sum(slots)]:
        slots[i] += 1
    return slots[0], slots[1], slots[2]


def mixed_selection(ranked: list[dict], *, rough: list[tuple[float, float]],
                    final: list[tuple[float, float]], count: int = 15,
                    gap: float = 0) -> list[dict]:
    """Use source seconds from one recording. Keep bucket labels off review pages."""
    preferred, discovery, experimental = quotas(count)
    if not 0 <= gap < float("inf") or any(
            not 0 <= a < b < float("inf") for a, b in rough + final):
        raise ValueError("Проверьте границы и отступ.")
    pool = []
    for c in ranked:
        if not 0 <= c["start"] <= c["peak"] < c["end"] <= c["start"] + 120:
            raise ValueError("Проверьте границы кандидата.")
        bonus = 0
        if any(a <= c["peak"] < b for a, b in final):
            bonus = 10
        elif any(a <= c["peak"] < b for a, b in rough):
            bonus = 4
        unseen = not any(c["start"] < b and a < c["end"] for a, b in rough + final)
        pool.append(dict(c, edit_bonus=bonus, outside_edits=unseen))

    picks: list[dict] = []

    def take(candidates: list[dict], size: int, bucket: str) -> None:
        for c in candidates:
            if size == 0:
                break
            if all(c["end"] + gap <= p["start"] or p["end"] + gap <= c["start"]
                   for p in picks):
                picks.append(dict(c, bucket=bucket))
                size -= 1

    ordered = sorted(pool, key=lambda c: priority_key(c, c["priority"] + c["edit_bonus"]))
    take(ordered, preferred, "preferred")
    quiet = [c for c in pool if not c["laugh_tracks"] and not c["edit_bonus"]]
    take(sorted(quiet, key=lambda c: (c.get("kind") != "speech", -c["score"], c["start"])),
         experimental, "experimental")
    outside = [c for c in pool if c["outside_edits"]]
    take(sorted(outside, key=lambda c: (-c["score"], c["start"])), discovery, "discovery")
    take(ordered, count - len(picks), "fallback")
    return sorted(picks, key=lambda c: c["start"])
