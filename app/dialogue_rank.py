"""Experimental ordering of laughter scenes with dialogue cues."""
import re
from math import isfinite

from app.scoring import VOICES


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
                   cues: list[tuple[bool, bool]]) -> list[int]:
    """Keep edit and scene ranks prominent. Bound dialogue credit to 15% of pool."""
    n = len(base)
    if (not n or any(len(v) != n for v in (edit, humor, cues))
            or not all(map(isfinite, base + edit + humor))):
        raise ValueError("Invalid ranking inputs")
    ranks = [{i: j for j, i in enumerate(sorted(range(n), key=lambda i: -scores[i]))}
             for scores in (base, edit, humor)]
    a, b, h = ranks
    return sorted(range(n), key=lambda i: (
        .4*a[i] + .4*b[i] + .2*h[i] - .15*n*any(cues[i]), i))
