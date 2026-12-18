"""Link Qwen-selected turns to observed laughter without inferring speaker counts."""
from app.humor_profile import dialogue_turns
from app.laugh_context import trusted
from app.scoring import VOICES


def reaction(row: dict, lines: list[dict], events: list[dict], confident: float) -> dict:
    turns = dialogue_turns(row, lines)
    reply = row["prediction"]
    n = reply["line"]
    if type(n) is not int or not 0 <= n <= len(turns) or not 0 < confident <= 1:
        raise ValueError("Invalid turn or threshold")
    if not n or reply["method"] in ("неясно", "нужен экран", "обычная речь"):
        return {"bonus": 0, "delays": {}}
    turn = turns[n-1]
    role = turn["role"]
    end = turn["end"]
    if not 0 <= turn["start"] <= end <= row["end"]:
        return {"bonus": 0, "delays": {}}
    delays = {}
    for e in events:
        track = e["role"]
        if track not in VOICES or e["category"] != "laughter":
            continue
        peak = e["peak"]
        if end <= peak < row["end"] and peak-end <= 4 and trusted(e, confident):
            delays[track] = min(delays.get(track, 4), peak-end)
    prior = turns[n-2] if n > 1 else None
    exchange = bool(prior and prior["role"] != role
                    and -1 <= turn["start"] - prior["end"] <= 5)
    bonus = 0
    if delays:
        bonus = (2 + 2 * (min(delays.values()) <= 2) + 2 * any(t != role for t in delays)
                 + 2 * (len(delays) == 2) + 2 * exchange)
    return dict(bonus=bonus, delays=delays, role=role, end=end, exchange=exchange)


def fuse(order: list[dict], lines: list[dict], events: list[dict], confident: float,
         *, include_rating: bool = False) -> list[dict]:
    """Add timing evidence to either the baseline or the Qwen-adjusted ranking."""
    result = []
    for row in order:
        evidence = reaction(row, lines, events, confident)
        start = row["priority"] if include_rating else row["baseline"]
        result.append(dict(row, reaction=evidence, priority=start + evidence["bonus"]))
    return sorted(result, key=lambda r: (-r["priority"], r["position"]))
