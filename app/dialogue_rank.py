"""Experimental ordering of laughter scenes with dialogue cues."""
import re
from math import isfinite

from app.scoring import VOICES
from app.joint_selection import midranks
from app.reaction_cues import ReactionCues, reaction_cues


def dialogue_cues(scene: dict, lines: list[dict]) -> tuple[bool, bool]:
    """Detect a changed phrase across voices and expectation versus outcome."""
    start, peak, end = (scene[k] for k in ("start", "peak", "end"))
    if not start <= peak < end:
        raise ValueError("Peak outside scene")
    turns = sorted((s for s in lines if s["role"] in VOICES and not s.get("review")
                    and max(start, peak - 16) <= s["start"] < min(end, peak + 5)
                    and s["end"] <= end), key=lambda s: s["start"])
    echo = reversal = False
    previous = None
    for s in turns:
        words = re.findall(r"[а-яёa-z]+", s["text"].lower())
        if not words:
            continue
        text = " ".join(words)
        if previous:
            last, tokens = previous
            if last["role"] != s["role"] and 0 <= s["start"] - last["end"] <= 3:
                echo |= any(tokens[-n:] == words[:n] and max(map(len, words[:n])) >= 4
                            and bool(set(words[n:]) - set(tokens))
                            for n in range(2, min(len(tokens), len(words) - 1) + 1))
        if abs(s["start"] - peak) <= 8:
            reversal |= bool(re.search(
                r"\b(?:думал[аи]?|хотел[аи]?|планировал[аи]?|ожидал[аи]?)\b"
                r".{2,100}\b(?:а|но|вместо|оказалось|в итоге)\b .+", text))
        previous = s, words
    return echo, reversal


def dialogue_order(base: list[float], edit: list[float], humor: list[float],
                   cues: list[tuple[bool, bool]], *,
                   reactions: list[ReactionCues] | None = None) -> list[int]:
    """Keep edit and scene ranks prominent. Bound dialogue credit to 15% of pool."""
    n = len(base)
    if (not n or any(len(v) != n for v in (edit, humor, cues))
            or not all(map(isfinite, base + edit + humor))):
        raise ValueError("Invalid ranking inputs")
    if reactions is not None and len(reactions) != n:
        raise ValueError("Unaligned reactions")
    a, b, h = map(midranks, (base, edit, humor))

    def credit(i: int) -> float:
        if any(cues[i]) or (reactions is not None and reactions[i].setback):
            return .15*n
        # Excitement alone is common in ordinary gameplay.
        if reactions is not None and reactions[i].individual and h[i] < n / 3:
            return .1*n
        return 0.

    return sorted(range(n), key=lambda i: (
        2*a[i] + 2*b[i] + h[i] - 5*credit(i), i))


def rank_scenes(scenes: list[dict], turns: list[list[dict]], predictions: list[dict]) -> list[int]:
    """Rank by predicted edit value, then humor, then dialogue and reactions."""
    pairs = list(zip(scenes, turns, strict=True))
    edit = [p["typed"]["edit"] for p in predictions]
    humor = [p["typed"]["humor"] for p in predictions]
    if any(not 1 <= v <= 10 for v in edit + humor):
        raise ValueError("Predictions must be between 1 and 10")
    ties = dialogue_order([s["score"] for s in scenes], edit, humor,
                          [dialogue_cues(s, t) for s, t in pairs],
                          reactions=[reaction_cues(s, t) for s, t in pairs])
    return sorted(ties, key=lambda i: (-edit[i], -humor[i]))


def review_batch(scenes: list[dict], turns: list[list[dict]], predictions: list[dict],
                 *, minimum: float = 4.75) -> tuple[list[int], list[int]]:
    """Return all qualifying and deferred indices, independent of page size.

    A prediction controls review workload only. Never assign an author's rating.
    """
    if not 1 <= minimum <= 10:
        raise ValueError("Invalid review threshold")
    if not scenes and not turns and not predictions:
        return [], []
    order = rank_scenes(scenes, turns, predictions)
    n = sum(predictions[i]["typed"]["edit"] >= minimum for i in order)
    return order[:n], order[n:]


def select_review(model: dict, rows: list[dict]) -> tuple[list[int], list[int]]:
    """Use the trained dual model on candidate feature rows before blind shuffling."""
    from app.dual_preference import predict

    if not rows:
        return [], []
    return review_batch([r["scene"] for r in rows], [r["turns"] for r in rows],
                        predict(model, rows))


def review_scenes(model: dict, rows: list[dict], candidates: list[dict], *,
                  blocked: tuple[tuple[float, float], ...] = ()) -> tuple[list[dict], list[int]]:
    """Rank non-overlapping rows, then recover setup from the full candidate pool."""
    from app.scene_links import restore_setups

    chosen, deferred = select_review(model, rows)
    selected = [dict(rows[i]["scene"], lines=rows[i]["turns"], row_index=i) for i in chosen]
    return restore_setups(selected, candidates, blocked=blocked), deferred
