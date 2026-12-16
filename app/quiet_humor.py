"""Speech-led review candidates. Laughter is measured separately, never required."""
import re
from bisect import bisect_left

from app.humor_context import CREDIT, _time
from app.scoring import VOICES
from app.settings import Laughter

PLAN = re.compile(r"\b(?:смотрите|смотри|попробую|попробовать|легко|изи|точно получится|сейчас я|я щас)\b")
FAIL = re.compile(r"\b(?:ой|упс|прости|не вышло|не получилось|промазал|промахнулся|не нравится|я умер|зря я)\b")
SHIFT = re.compile(r"\b(?:наоборот|зато|а не|так сказать|не .{1,48}?(?:просто|только|зато|а вот))\b")
ASK = re.compile(r"^(?:а )?(?:как|куда|чем|зачем|какой|какая|какие|кого|что значит)\b")
NO = re.compile(r"^(?:нет|неа|не|неправильно)[.!]?$")


def _key(text: str) -> str:
    return text.casefold().replace("ё", "е").strip()


def _roots(text: str) -> set[str]:
    return {w[:5] for w in re.findall("[а-я]{4,}", text)
            if w not in {"тебя", "меня", "тебе", "просто", "сейчас", "только", "блять",
                         "блядь", "этот", "этого", "давай", "когда", "вообще", "тоже"}}


def _turn(lines: list[dict], i: int) -> tuple[int, str] | None:
    text = lines[i]["key"]
    prev = lines[i-1]
    if lines[i]["start"] - prev["end"] > 4:
        return None
    if i >= 2 and NO.fullmatch(prev["key"]) and len(text.split()) >= 2:
        prior = lines[i-2]
        if (len({prior["role"], prev["role"], lines[i]["role"]}) > 1 and prev["end"] - prior["end"] <= 4
                and prior["key"].split()[0] == text.split()[0]):
            return i-2, "replacement"
    if (ASK.search(prev["key"]) and "?" in prev["key"]
            and re.match(r"^(?:я )?(?:не знаю|без понятия)\b", text)):
        return i-1, "reversal"
    if "?" in text and prev["role"] != lines[i]["role"]:
        for a in re.findall("[а-я]{7,}", prev["key"]):
            for b in re.findall("[а-я]{7,}", text):
                if (len(a) != len(b) and (a[1:] == b or b[1:] == a)
                        or a != b and a[1:] == b[1:]):
                    return i-1, "misheard"
    roots = _roots(text)
    for j in range(i-1, max(-1, i-6), -1):
        row = lines[j]
        if lines[i]["start"] - row["end"] > 9 or lines[j+1]["start"] - row["end"] > 4:
            break
        other = row["key"]
        shared = roots & _roots(other)
        if SHIFT.search(text) and shared:
            return j, "echo"
        if FAIL.search(text) and PLAN.search(other) and (shared or row["role"] == lines[i]["role"]):
            return j, "failed_plan"
        if (shared and ASK.search(text) and "?" in text and row["role"] != lines[i]["role"]
                and i-j <= 2 and i+1 < len(lines) and "?" in lines[i+1]["key"]
                and lines[i+1]["start"] - lines[i]["end"] <= 2):
            return j, "follow_up"
    return None


def quiet_candidates(speech: list[dict], events: list[dict], start: float, end: float,
                     limits: Laughter) -> list[dict]:
    """Return source-time windows with explicit evidence, not a humor probability."""
    if _time(end) <= _time(start) or not 0 <= limits.candidate <= limits.confident <= 1:
        raise ValueError("Неверный интервал или пороги.")
    lines = []
    for s in speech:
        if s["role"] not in VOICES:
            continue
        a, b = _time(s["start"]), _time(s["end"])
        if b <= a:
            raise ValueError("Неверная длительность реплики.")
        text = s["text"].strip()
        if a < end and b > start and text and not CREDIT.fullmatch(text):
            lines.append(dict(start=max(a, start), end=min(b, end), role=s["role"],
                              text=text, key=_key(text)))
    lines.sort(key=lambda s: s["start"])
    peaks = []
    for e in events:
        if e["role"] in VOICES and e["category"] == "laughter":
            score = _time(e["score"])
            if score > 1:
                raise ValueError("Оценка вне диапазона.")
            peaks.append((_time(e["peak"]), score))
    peaks.sort()
    windows = []
    for i in range(1, len(lines)):
        turn = _turn(lines, i)
        if turn is None:
            continue
        j, kind = turn
        last = i+1 if kind == "follow_up" else i
        if last+1 < len(lines) and lines[last+1]["start"] - lines[last]["end"] <= 2:
            last += 1
        left = max(start, lines[j]["start"] - 1)
        right = min(end, max(x["end"] for x in lines[j:last+1]) + 1)
        if right-left > 120:
            continue
        lo, hi = bisect_left(peaks, (left,)), bisect_left(peaks, (right,))
        peak = max((v for _, v in peaks[lo:hi]), default=None)
        if peak is not None and peak >= limits.confident:
            continue
        payoff = lines[i+1 if kind == "follow_up" else i]["start"]
        cue = dict(kind=kind, setup=lines[j]["start"], payoff=payoff)
        windows.append(dict(start=left, end=right, cues=[cue],
                            weak=peak is not None and peak >= limits.candidate))
    result = []
    for window in sorted(windows, key=lambda w: w["start"]):
        if (result and window["start"] < result[-1]["end"]
                and window["end"] - result[-1]["start"] <= 120):
            group = result[-1]
            group["end"] = max(group["end"], window["end"])
            group["weak"] |= window["weak"]
            group["cues"].extend(window["cues"])
        else:
            result.append(window)
    return result
