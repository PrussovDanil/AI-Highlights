"""Experimental review windows inside one candidate, in source seconds."""
import math
import re

from app.settings import Laughter

CREDIT = re.compile(r"^субтитры (?:сделал[аи]?|создал[аи]?|подготовил[аи]?)\s+\S+[.!]?$", re.I)
CORRECTION = re.compile(r"\bа не\s+([а-яё]{5,})", re.I)


def _time(value: float) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError("Нужно конечное неотрицательное время.")
    return value


def review_windows(speech: list[dict], events: list[dict], start: float, end: float,
                   limits: Laughter) -> list[dict]:
    """Preserve independent reactions, including explanations after the last peak."""
    if not 0 < _time(end) - _time(start) <= 120:
        raise ValueError("Нужен фрагмент до 120 секунд.")
    lines = []
    for row in speech:
        a, b = _time(row["start"]), _time(row["end"])
        if b <= a:
            raise ValueError("Неверные границы реплики.")
        text = row["text"].strip()
        if a < end and b > start and text and not CREDIT.fullmatch(text):
            lines.append(dict(start=max(a, start), end=min(b, end), text=text, role=row["role"]))
    lines.sort(key=lambda x: x["start"])
    peaks = set()
    for e in events:
        if e["category"] != "laughter" or e["role"] not in ("microphone", "discord"):
            continue
        t, score = _time(e["peak"]), _time(e["score"])
        if score > 1:
            raise ValueError("Оценка вне диапазона.")
        if start <= t < end and score >= limits.confident:
            peaks.add((t, e["role"]))
    groups: list[list[tuple[float, str]]] = []
    for peak in sorted(peaks):
        if not groups or peak[0] - groups[-1][-1][0] > 5 or peak[0] - groups[-1][0][0] > 20:
            groups.append([])
        groups[-1].append(peak)
    result = []
    for group in groups:
        first, last = group[0][0], group[-1][0]
        before = [s for s in lines if first - 8 <= s["start"] <= first]
        after = [s for s in lines if last < s["start"] <= last + 6]
        a = min([max(start, first-3)] + [s["start"] for s in before[-3:]])
        b = max([min(end, last+2)] + [s["end"] for s in after[:2]]
                + [s["end"] for s in lines if s["start"] <= last < s["end"]])
        result.append(dict(start=a, end=b, first=first, last=last,
                           shared=len({role for _, role in group}) > 1,
                           sustained=last-first >= 2, correction=False))
    for i, line in enumerate(lines):
        match = CORRECTION.search(line["text"])
        if not match:
            continue
        stem = match[1][:5].casefold()
        prior = next((s for s in reversed(lines[:i]) if line["start"]-s["start"] <= 8
                      and any(w.startswith(stem) for w in re.findall("[а-яё]+", s["text"].casefold()))), None)
        if prior is None:
            continue
        nearby = [r for r in result if r["first"] is not None and r["first"]-3 <= line["start"] <= r["last"]+5]
        if nearby:
            r = min(nearby, key=lambda x: abs(x["last"]-line["start"]))
            r.update(start=min(prior["start"], r["start"]), end=max(line["end"], r["end"]),
                     correction=True)
        else:
            result.append(dict(start=prior["start"], end=line["end"], first=None, last=None,
                               shared=False, sustained=False, correction=True))
    for r in result:
        r["dialogue"] = [s for s in lines if s["start"] < r["end"] and s["end"] > r["start"]]
    return sorted(result, key=lambda x: x["start"])


def review_groups(speech: list[dict], events: list[dict], start: float, end: float,
                  limits: Laughter) -> list[dict]:
    """Combine overlapping previews without conflating their individual reactions."""
    groups: list[dict] = []
    for beat in review_windows(speech, events, start, end, limits):
        if not groups or beat["start"] >= groups[-1]["end"]:
            groups.append(dict(start=beat["start"], end=beat["end"], beats=[], priority=False))
        group = groups[-1]
        group["end"] = max(group["end"], beat["end"])
        group["beats"].append(beat)
        if beat["shared"] or beat["sustained"] or beat["correction"]:
            group["priority"] = True
    return groups
