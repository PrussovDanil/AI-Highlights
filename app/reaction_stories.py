"""Adjust already ranked windows from a single recording before pagination."""
from math import isfinite

from app.laugh_context import dialogue_bridge, linked_waves
from app.setup_probe import probe
from app.story_dialogue import linked_start, topic_break


def stories(ranked: list[dict], lines: list[dict], events: list[dict],
            duration: float, *, dialogue: bool = True) -> list[dict]:
    """Preserve the highest-ranked member and retain the original cuts for comparison."""
    if not isfinite(duration) or duration <= 0:
        raise ValueError("Invalid duration")
    speech = sorted((s for s in lines if s["role"] in ("microphone", "discord")
                     and not s.get("review")), key=lambda s: s["start"])
    waves = [e for e in events if e["role"] in ("microphone", "discord")
             and e["category"] == "laughter" and e.get("feedback") not in ("rejected", "uncertain")]
    windows = []
    for rank, row in enumerate(ranked):
        a, b = row["start"], row["end"]
        if not 0 <= a <= row["peak"] < b <= duration or b > a + 120:
            raise ValueError("Invalid candidate")
        local = [s for s in speech if a - 30 <= s["start"] < b]
        hits = [e for e in waves if a <= e["peak"] < b]
        hint = probe(local, hits, a, b)
        start = hint["proposals"].get("early", a)
        if dialogue and hint["detected"]:
            start = linked_start(local, start, hint["first"], b)
        # Associate overlapping proposals with their own peak, not the loudest neighbour.
        near = min(hits, key=lambda e: abs(e["peak"] - row["peak"]), default=None)
        point = None
        if near and abs(near["peak"] - row["peak"]) <= 4 and near.get("tier") == "confident":
            point = near["peak"]
        windows.append(dict(rank=rank, start=start, end=b, point=point,
                            parts=[dict(start=a, end=b, peak=row["peak"], reaction=point)]))

    ordered = sorted((w for w in windows if w["point"] is not None),
                     key=lambda w: (w["point"], w["rank"]))
    groups = [w for w in windows if w["point"] is None]
    last = None
    for w in ordered:
        t = w["point"]
        if last is not None:
            prev = last["point"]
            a, b = min(last["start"], w["start"]), max(last["end"], w["end"])
            if 0 < t - prev <= 18 and b <= a + 120:
                context = [s for s in speech if a <= s["start"] < s["end"] <= b]
                connected = dialogue_bridge(context, prev, t) or (
                    t - prev <= 13 and linked_waves(context, prev, prev, t))
                boundary = topic_break(context, prev, t) if dialogue and connected else None
                if boundary is not None:
                    if (w["start"] < boundary < last["end"]
                            and max(p["peak"] for p in last["parts"]) < boundary <= w["parts"][0]["peak"]
                            and boundary - last["start"] >= 5 and w["end"] - boundary >= 5):
                        last["end"] = w["start"] = boundary
                        w["floor"] = boundary
                elif connected and w["start"] >= last.get("floor", 0):
                    last.update(start=a, end=b, point=t, rank=min(last["rank"], w["rank"]))
                    last["parts"].extend(w["parts"])
                    continue
        groups.append(w)
        last = w

    result = []
    for group in sorted(groups, key=lambda w: w["rank"]):
        row = ranked[group["rank"]]
        if (len(group["parts"]) > 1 or group["start"] != row["start"]
                or group["end"] != row["end"]):
            row = dict(row, start=group["start"], end=group["end"], parts=group["parts"])
        result.append(row)
    return result
