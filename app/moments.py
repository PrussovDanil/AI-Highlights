"""Find additional speech-led moments in gaps between laughter scenes."""

import re

from app.laugh_context import priority_key
from app.scoring import VOICES, _near, _time


SURPRISE = re.compile(
    r"\b(?:ого|офигеть|нифига|нихуя|ничего себе|как так|в смысле|да ладно|"
    r"наконец[ -]то|вот это я понимаю|да ты что|серьезно|уху|ура|какого черта)\b"
)
STORY = re.compile(
    r"\b(?:как будто|представь(?:те)?|прикинь(?:те)?|прикол|и так(?:ой|ая|ие)|"
    r"в итоге|не ожидал[аи]?|внезапно|а оказалось|зато|вместо этого)\b"
)
PLAY = re.compile(
    r"\b(?:спас\w*|вытащил\w*|затащил\w*|снес\w*|сносим|успел\w*|побед\w*|"
    r"аккуратн\w*|ультанул\w*|убил\w*|убива\w*|остался один|минус \w+)\b"
)


def _gaps(start, end, blocked):
    cursor = start
    for row in sorted(blocked, key=lambda r: r["start"]):
        if cursor < row["start"]:
            yield cursor, min(end, row["start"])
        cursor = max(cursor, row["end"])
        if cursor >= end:
            return
    if cursor < end:
        yield cursor, end


def _signals(line, previous, sounds):
    text = line["text"].lower().replace("ё", "е")
    cues = []
    if SURPRISE.search(text):
        cues.append((18, "возможное удивление или эмоциональная реакция"))
    if STORY.search(text):
        cues.append((16, "сравнение или поворот в рассказе"))
    if "!" in text:
        cues.append((8, "восклицание в расшифровке"))
    if PLAY.search(text):
        cues.append((12, "реплика об игровом действии"))
    if previous and previous["end"] >= line["start"] - 2:
        change = previous["role"] != line["role"]
        if ("?" in previous["text"] and previous["start"] < line["start"]
                and (change or len(text.split()) <= 5)):
            cues.append((20, "быстрый ответ после вопроса"))
        elif change and ("?" in text or "!" in text):
            cues.append((14, "встречная реплика другого участника"))
    if re.search(r"\b(?:беги|назад|держись|успели|осторожно)\b", text):
        cues.append((12, "короткая команда или реакция"))
    if not cues:
        return []
    near = _near(sounds, line["start"] - 2, line["end"] + 2)
    if any(e["role"] in VOICES and e["category"] in ("shout", "groan", "gasp") for e in near):
        cues.append((8, "рядом слышна возможная голосовая реакция"))
    if any(e["role"] == "game" and e["category"] == "gunfire" for e in near):
        cues.append((6, "рядом возможна стрельба в игре"))
    return cues


def join_wordplay(scenes: list[dict], segments: list[dict]) -> list[dict]:
    """Join a short question and its delayed sound-alike reply across a cut."""
    result = []
    for scene in sorted(scenes, key=lambda s: s["start"]):
        if (result and scene["start"] - result[-1]["end"] <= 2
                and scene["end"] - result[-1]["start"] <= 120):
            prev = result[-1]
            cut = prev["end"]
            questions = [s for s in segments if not s.get("review") and "?" in s["text"]
                         and max(prev["start"], cut-6) <= s["start"] < cut]
            replies = [s for s in segments if not s.get("review")
                       and scene["start"] <= s["start"] < min(scene["end"], cut+8)]
            if any(q["role"] != r["role"] and a != b and a[-6:] == b[-6:]
                   for q in questions for r in replies
                   for a in re.findall("[а-яё]{6,}", q["text"].lower())
                   for b in re.findall("[а-яё]{6,}", r["text"].lower())):
                lead = min((prev, scene), key=priority_key)
                result[-1] = dict(lead, start=prev["start"], end=scene["end"], kind="dialogue",
                                  laugh_context=prev.get("laugh_context", []) + scene.get("laugh_context", []),
                                  reasons=[f"{_time(cut)} — возможная игра слов на стыке сцен."]
                                  + prev["reasons"] + scene["reasons"],
                                  doubts=prev["doubts"] + scene["doubts"])
                continue
        result.append(scene)
    return result


def extra_scenes(segments, events, existing, start, end):
    """Keep speech and game evidence independent of the laughter score."""
    active = [e for e in events if e.get("feedback") != "rejected"]
    blocked = existing + [e for e in active if e["category"] == "laughter"]
    clean = sorted((s for s in segments if s["role"] in VOICES and not s.get("review")
                    and s["text"].strip()), key=lambda s: s["start"])
    proposals = []
    for left, right in _gaps(start, end, blocked):
        lines = [s for s in clean if left <= s["start"] < s["end"] <= right]
        sounds = [e for e in active if left <= e["peak"] < right]
        for i, line in enumerate(lines):
            cues = _signals(line, lines[i-1] if i else None, sounds)
            if sum(weight for weight, _ in cues) < 16:
                continue
            peak = (line["start"] + line["end"]) / 2
            first, last = line["start"], line["end"]
            for row in reversed(lines[:i]):
                if row["end"] < first - 3 or row["start"] < line["start"] - 10:
                    break
                first = row["start"]
            for row in lines[i+1:]:
                if row["start"] > last + 3 or row["end"] > line["end"] + 8:
                    break
                last = max(last, row["end"])
            begin, finish = max(left, first - 1), min(right, last + 1.5)
            for row in lines:
                if begin < row["end"] <= first:
                    begin = row["end"]
                if last <= row["start"] < finish:
                    finish = row["start"]
            if finish - begin < 2:
                continue
            reasons = [f"{_time(peak)} — {label}." for _, label in cues]
            score = 20 + sum(weight for weight, _ in cues)
            if len({r["role"] for r in _near(lines, first, last)}) > 1:
                score += 8
                reasons.append(f"{_time(first)} — в эпизоде участвуют обе дорожки.")
            proposals.append(dict(start=begin, end=finish, peak=peak, score=min(100, score),
                                  kind="speech", reasons=reasons,
                                  doubts=["Проверьте смысл реплик и происходящее в игре."]))
    selected = []
    for scene in sorted(proposals, key=priority_key):
        if not _near(selected, scene["start"], scene["end"]):
            selected.append(scene)
    return selected
