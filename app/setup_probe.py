"""Candidate lead-ins and reaction features, independent of author feedback."""
from math import isfinite

from app.laugh_context import CONTINUATION, _echo, _useful, trace


def probe(lines: list[dict], events: list[dict], start: float, end: float) -> dict:
    """Return possible earlier starts, never change a clip or infer missing labels."""
    if not 0 <= start < end <= start + 120 or not isfinite(end):
        raise ValueError("Invalid scene")
    left = max(0., end - 120, start - 30)
    speech = sorted((s for s in lines if s["role"] in ("microphone", "discord")
                     and left <= s["start"] < s["end"] <= end and _useful(s)),
                    key=lambda s: s["start"])
    waves = [e for e in events if e["role"] in ("microphone", "discord")
             and e["category"] == "laughter" and start <= e["peak"] < end]
    strongest = max(waves, key=lambda e: e["score"], default=None)
    anchor = strongest["peak"] if strongest else (start + end) / 2
    first = anchor
    for e in sorted(waves, key=lambda e: -e["peak"]):
        if 0 < first - e["peak"] <= 4:
            first = e["peak"]
    link = trace(speech, first, anchor, left, end)
    before = [s for s in speech if s["start"] < start]
    opening = [s for s in speech if start <= s["start"] < start + 5]
    proposals = {}

    def suggest(key: str, at: float) -> None:
        if at < start:
            proposals[key] = max(left, round(at - .3, 3))

    suggest("fixed", first - 16)
    if link["setup"] is not None and link["link"] not in ("nearby", "unknown"):
        suggest("trace", link["setup"])
    if strongest:
        suggest("wave", first - 12)
        if first - start < 8:
            proposed = proposals.get("wave", start)
            for line in reversed(speech):
                if line["start"] < proposed < line["end"]:
                    proposed = max(left, round(line["start"] - .3, 3))
            if proposed < start:
                proposals["early"] = proposed
    cursor = start
    for s in reversed(before):
        if s["end"] < cursor - 2 or s["start"] < start - 15:
            break
        if s["end"] > start or opening:
            cursor = s["start"]
            suggest("chain", cursor)
    for s in reversed(before):
        if s["end"] < start - 8:
            continue
        if s["end"] > start or any(
            _echo(s, o) or (o["start"] - s["end"] <= 4 and
                            (CONTINUATION.search(o["text"].strip()) or
                             ("?" in s["text"] and o["role"] != s["role"])))
            for o in opening
        ):
            suggest("bridge", s["start"])
            break
    nearby = [s for s in speech if first - 8 <= s["start"] < first]
    game = [e for e in events if e["role"] == "game" and first - 5 <= e["peak"] < first]
    turns = sum(a["role"] != b["role"] for a, b in zip(nearby, nearby[1:]))
    features = [
        float(bool(waves)), float(len(waves)), float(len({e["role"] for e in waves})),
        float(len(nearby)), float(turns), float(any("?" in s["text"] for s in nearby)),
        min([max(0., first - s["end"]) for s in nearby] + [8.]),
        float(link["link"] not in ("unknown", "nearby")),
        float(bool(strongest and nearby and strongest["role"] != nearby[-1]["role"])),
        float(len(game)), max([e["score"] for e in game] + [0.]),
    ]
    return dict(anchor=anchor, first=first, detected=bool(waves), link=link,
                proposals=proposals, features=features)
