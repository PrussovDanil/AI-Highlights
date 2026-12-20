"""Experimental review-only fallback for short reactions in uncovered gaps."""
import re

EXCLAMATION = re.compile(r"(?:о+|а+|ой|ого|ух|ах|опа|вау|воу|ох|блин)[!?.…]*", re.I)


def reactions(lines: list[dict], candidates: list[dict], duration: float) -> list[dict]:
    """Find a brief interjection followed by an emphatic remark from the same voice."""
    if not 0 < duration < float("inf"):
        raise ValueError("Invalid recording length")
    last = {}
    result = []
    for line in sorted(lines, key=lambda x: x["start"]):
        role = line["role"]
        if role not in ("microphone", "discord") or line.get("review"):
            continue
        before = last.get(role)
        last[role] = line
        if not before or not EXCLAMATION.fullmatch(before["text"].strip()):
            continue
        text = line["text"].strip()
        if not (0 <= before["start"] < before["end"] <= line["start"] < line["end"] <= duration
                and before["end"] - before["start"] <= 1.5
                and line["start"] - before["end"] <= 2.5
                and 2 <= len(text.split()) <= 9 and text.endswith(("!", "?"))):
            continue
        left = max(0, before["start"] - 6)
        right = min(duration, line["end"] + 2)
        for other in candidates:
            if other["end"] <= before["start"]:
                left = max(left, other["end"])
            elif other["start"] >= line["end"]:
                right = min(right, other["start"])
            else:
                break
        else:
            if result and left < result[-1]["end"]:
                continue
            result.append(dict(start=left, end=right, peak=line["start"], role=role))
    return result
