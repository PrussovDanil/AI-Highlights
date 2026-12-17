"""Compare a text anchor with the first supported laughter in a cut."""
import math
import re

_LAUGH = re.compile(r"[аеихоуэ]*х[аеиоэу]+х[аеиоэу][ахеиоуэ]*", re.I)


def reaction_trace(lines: list[dict], events: list[dict], start: float, end: float,
                   anchor: float | None) -> dict:
    """Return timing evidence, never a causal verdict or a replacement edit."""
    if not 0 <= start < end or not math.isfinite(end):
        raise ValueError("Invalid scene")
    rows = sorted((x for x in lines if not x.get("review")
                   and x["role"] in {"microphone", "discord"}
                   and start <= x["start"] < end and x["start"] < x["end"]),
                  key=lambda x: x["start"])
    peaks = [e["peak"] for e in events if e["category"] == "laughter"
             and e.get("tier") == "confident" and e["role"] in {"microphone", "discord"}
             and start <= e["peak"] < end]
    if not peaks:
        return {"status": "unconfirmed"}
    peak = min(peaks)
    laughs = [x for x in rows if _LAUGH.fullmatch(re.sub(r"[\W_]+", "", x["text"]))]
    onset = min([peak] + [x["start"] for x in laughs if 0 <= peak - x["start"] <= 8])
    speech = [x for x in rows if x not in laughs and x["start"] < onset
              and len(re.findall(r"\w+", x["text"])) >= 2]
    candidates = [x for x in speech if x["end"] >= onset - 8]
    last = max(candidates, key=lambda x: (min(x["end"], onset), x["start"]), default=None)
    setup = [x for x in speech if last and last["start"] - 15 <= x["start"] < last["start"]]
    status = "missing" if anchor is None else "before" if anchor < onset else "during_or_after"
    return dict(status=status, peak=peak, onset=onset, candidate=last,
                setup=setup[-1] if setup else None)
