"""Review-only search backwards from laughter peaks on the source clock."""
from math import isfinite

from app.laugh_context import LOOKBACK, trace, trusted
from app.scoring import VOICES

VERSION = "backwards-v1"


def _before(line: dict, peak: float, partial: bool) -> dict | None:
    if line["end"] <= peak:
        return dict(start=line["start"], end=line["end"], text=line["text"],
                    role=line["role"], partial=False)
    if not partial:
        return None
    words = []
    last = line["start"]
    for word in line.get("words") or []:
        if not last <= word["start"] <= word["end"] <= peak:
            break
        words.append(word["word"].strip())
        last = word["end"]
    if not words or last <= line["start"]:
        return None
    return dict(start=line["start"], end=last, text=" ".join(words),
                role=line["role"], partial=True)


def backwards(scene: dict, lines: list[dict], events: list[dict], confident: float,
              *, partial: bool = True) -> list[dict]:
    """Keep only words available by the peak. A link is a hypothesis, not a label."""
    a, b = scene["start"], scene["end"]
    if not 0 <= a < b or not isfinite(b) or b-a > 120 or not 0 < confident <= 1:
        raise ValueError("Invalid scene or threshold")
    peaks = sorted({(e["peak"], e["role"]) for e in events if e["role"] in VOICES
                    and e["category"] == "laughter" and a <= e["peak"] < b
                    and trusted(e, confident)})
    result = []
    for peak, track in peaks:
        turns = sorted((item for t in lines if t["role"] in VOICES and not t.get("review")
                        and max(a, peak-LOOKBACK) <= t["start"] < peak
                        and t["start"] < t["end"] and isfinite(t["end"])
                        and (item := _before(t, peak, partial)) is not None),
                       key=lambda t: t["start"])
        match = trace(turns, peak, peak, a, peak)
        def unique(start: float | None) -> dict | None:
            found = [t for t in turns if t["start"] == start]
            return found[0] if len(found) == 1 else None
        answer = unique(match["response"])
        setup = unique(match["setup"])
        if answer is None or peak-answer["end"] > 4:
            answer = setup = None
        if setup is answer:
            setup = None
        result.append(dict(peak=peak, track=track, setup=setup, answer=answer,
                           link=match["link"] if setup else "nearby" if answer else "unknown"))
    return result
