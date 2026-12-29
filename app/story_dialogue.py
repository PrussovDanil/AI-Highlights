"""Conservative dialogue cues for extending or separating reaction windows."""
import re

from app.laugh_context import CONTINUATION, _echo, _useful

RESET = re.compile(r"^(?:кстати|слушай(?:те)?|ладно|короче|погоди(?:те)?|подожди(?:те)?|"
                   r"так[,!]|оп[,!]|а теперь|смотри(?:те)?|ой[,!])", re.I)
CALLOUT = re.compile(r"\b(?:справа|слева|сзади|впереди|стан|ульт\w*|хп|враг\w*|"
                     r"на мне|за тобой|в твою|отходим|беги(?:те)?|помоги(?:те)?|стреляй\w*)\b", re.I)
REPLY = re.compile(r"^(?:ну (?:как бы |конечно|да|нет)|потому что|в смысле|"
                   r"да[, ]|нет[, ]|это (?:же|ты)|а я |я же |конечно)", re.I)


def topic_break(lines: list[dict], first: float, second: float) -> float | None:
    """Look for a reset or new tactical call near the next reaction."""
    rows = [s for s in lines if first - 10 <= s["start"] < second + 3 and _useful(s)]
    for i, row in enumerate(rows):
        t = row["start"]
        if not first + 1 < t <= second or not i:
            continue
        old = rows[max(0, i-4):i]
        new = [s for s in rows[i:] if s["start"] <= t + 3]
        text = row["text"].strip()
        reset = RESET.search(text)
        tactical = any(CALLOUT.search(s["text"]) for s in new)
        if not reset and not (CALLOUT.search(text) and t - old[-1]["end"] >= 2):
            continue
        if any(_echo(p, s) for p in old for s in new):
            continue
        if tactical and not any(CALLOUT.search(s["text"]) for s in old):
            return t
        if reset and (t - old[-1]["end"] >= 2 or text.lower().startswith(("кстати", "а теперь"))):
            return t
    return None


def linked_start(lines: list[dict], start: float, reaction: float, end: float) -> float:
    """Look back at most two conversational turns without crossing a topic break."""
    floor = max(0., end - 120, start - 20)
    rows = [s for s in lines if floor <= s["start"] < s["end"] <= end and _useful(s)]
    edge = start
    for _ in range(2):
        opening = [s for s in rows if edge <= s["start"] < min(edge+6, reaction)]
        if not opening:
            break
        found = False
        for prior in reversed(rows):
            if prior["start"] >= edge or prior["end"] < edge - 10:
                continue
            for reply in opening:
                gap = reply["start"] - prior["end"]
                pair = prior["role"] != reply["role"]
                echo = _echo(prior, reply)
                question = "?" in prior["text"] and "?" not in reply["text"]
                response = REPLY.search(reply["text"].strip())
                continuation = CONTINUATION.search(reply["text"].strip())
                if not (-1 <= gap <= (12 if pair and response else 8)
                        and (echo or (pair and (question or response))
                                            or (gap <= 2 and continuation))):
                    continue
                if topic_break(rows, prior["start"], reply["start"]) is not None:
                    continue
                edge = max(floor, round(prior["start"] - .3, 3))
                found = True
                break
            if found:
                break
        if not found:
            break
    return edge
