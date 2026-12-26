"""Locate dialogue cues for human review without attributing laughter to speech."""

import re

from app.speech_facts import dialogue, words

MARKERS = {
    "wording": re.compile(r"\b(?:оговорил[а-я]*|ослышал[а-я]*|переведи|переводи|"
                          r"как ты сказал[аи]?|что ты сейчас сказал[а]?|в смысле|"
                          r"не так понял[аи]?|послышалось|двусмысленн\w*)\b"),
    "irony": re.compile(r"\b(?:ну (?:да конечно|спасибо|молодец|красавчик|гениально)|"
                        r"очень смешно|кто бы мог подумать|вот это (?:признание|поворот)|"
                        r"сарказм|шучу|пошутил[аи]?|смешная шутка)\b"),
    "correction": re.compile(r"\b(?:то есть нет|ой не|точнее|вернее|я хотел сказать|"
                             r"не в том смысле|наоборот)\b"),
}
STOP = frozenset("блядь блять просто короче вообще сейчас давай давайте потому который этого".split())


def dialogue_cues(lines: list[dict]) -> list[dict]:
    """Return 1-based evidence references, with zero at the detected reaction."""
    hits = []
    recent = []
    for row in sorted(dialogue(lines, False), key=lambda x: x["at"]):
        if not -15 <= row["at"] <= 5:
            continue
        tokens = words(row["phrases"][0])
        text = " ".join(tokens)
        for tag, pattern in MARKERS.items():
            if pattern.search(text):
                hits.append(dict(kind=tag, refs=[row["line"]]))
        recent = [x for x in recent if row["at"] - x[0]["at"] <= 6]
        content = {t for t in tokens if len(t) >= 4 and t not in STOP}
        negated = {t for prev, t in zip(tokens, tokens[1:]) if prev == "не"}
        for earlier, old_negated, old in reversed(recent):
            same = earlier["speaker"] == row["speaker"]
            shared = content & old
            flipped = shared & (negated ^ old_negated)
            if flipped or (not same and len(shared) >= 2):
                kind = "negation" if flipped else "echo"
                hits.append(dict(kind=kind, refs=[earlier["line"], row["line"]]))
                break
        recent.append((row, negated, content))
    return hits


def reaction_exchange(lines: list[dict]) -> list[int]:
    """Find an A2 lead-in and an A1 reply around zero, not proof of a joke."""
    lead = None
    for row in sorted(dialogue(lines, False), key=lambda x: x["at"]):
        if row["speaker"] == "A2" and -5 <= row["at"] <= 0:
            lead = row
        if (lead and row["speaker"] == "A1" and -1 <= row["at"] <= 4
                and 0 < row["at"] - lead["at"] <= 6):
            return [lead["line"], row["line"]]
    return []
