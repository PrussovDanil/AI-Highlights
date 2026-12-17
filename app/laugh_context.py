"""Trace plausible links to a laugh without treating timing as proof of a joke."""
import re

from app.humor_context import CREDIT

LOOKBACK = 30
TAIL = 10
MAX_SCENE = 120
FILLER = re.compile(r"(?:а+|о+|э+|(?:ха)+|(?:ах)+|да|ну|угу|ага|м+|бля(?:дь)?)", re.I)
CONTINUATION = re.compile(r"^(?:я[- ]то|я (?:думал|надеялся|хотел)|а (?:не|он|ты)|"
                          r"потому что|поэтому|в смысле|просто|зато|то есть|короче|вот почему)\b", re.I)
PIVOT = re.compile(r"^(?:ну ладно[, ]+я|зато|хотя бы|ну зато|я[- ]то думал|в итоге|ничего не)\b", re.I)
COMMON = {"ладно", "короче", "хорошо", "знаешь", "просто", "сейчас", "только", "теперь", "вообще", "давай", "блядь", "блять",
          "тогда", "потом", "этого", "очень", "когда", "нахуй", "может", "здесь"}


def _words(line: dict) -> set[str]:
    return {w[:5] for w in re.findall("[а-я]{5,}", line["text"].lower().replace("ё", "е"))
            if w not in COMMON}


def _useful(row: dict) -> bool:
    text = row["text"].strip()
    return (not row.get("review") and not CREDIT.fullmatch(text)
            and any(not FILLER.fullmatch(w) for w in re.findall(r"\w+", text)))


def linked_waves(lines: list[dict], first: float, last: float, next_end: float) -> bool:
    """Join nearby waves only when a later remark refers back to the setup."""
    prior = [s for s in lines if first-10 <= s["start"] < last and _useful(s)]
    return any(last <= s["start"] < next_end+6 and _useful(s) and _echo(p, s)
               for s in lines for p in prior)


def _echo(left: dict, right: dict) -> bool:
    return (left["text"].casefold() != right["text"].casefold()
            and bool(_words(left) & _words(right)))


def dialogue_bridge(lines: list[dict], last: float, following: float) -> bool:
    """Require speech across the gap, not just proximity of two laughs."""
    rows = [x for x in lines if last-2 <= x["start"] < following+1 and _useful(x)]
    if len(rows) < 2 or rows[0]["start"] > last+4:
        return False
    # A repeated name or phrase can complete a joke after the second reaction.
    if following-last <= 13 and any(
            len(_words(x) & _words(y)) >= 2 for x in rows
            for y in lines if following <= y["start"] <= following+10 and _useful(y)):
        return True
    cursor = last
    for row in rows:
        if row["start"] > cursor+4:
            return False
        cursor = max(cursor, row["end"])
    if cursor < following-4:
        return False
    echoed = any(_echo(x, y) for i, x in enumerate(rows) for y in rows[i+1:])
    if following-last > 13:
        return echoed and any("?" in x["text"] for x in rows)
    return echoed or (len(rows) >= 3 and len({x["role"] for x in rows}) > 1)


def story_tail(lines: list[dict], first: float, last: float, finish: float,
               limit: float) -> float:
    """Follow complete sentences while the same exchange continues."""
    prior = [s for s in lines if first-8 <= s["start"] < last and _useful(s)]
    cursor = last
    for row in lines:
        if row["start"] < last or not _useful(row):
            continue
        if row["start"] > last+40 or row["end"] > limit:
            break
        if row["start"] > cursor+4:
            if row["start"] > cursor+8 or not any(_echo(p, row) for p in prior[-4:]):
                break
        related = (any(_echo(p, row) for p in prior[-6:])
                   or CONTINUATION.search(row["text"].strip())
                   or (prior and prior[-1]["text"].rstrip().endswith((",", "?", "…"))))
        phrase = re.findall(r"\w+", row["text"].casefold())[:2]
        repeated = len(phrase) == 2 and any(
            " ".join(phrase) in " ".join(re.findall(r"\w+", p["text"].casefold()))
            for p in prior[-3:])
        # A long conversation can drift. Require a callback to the initial exchange.
        if row["start"] > last+14 and not any(
                p["start"] <= last+5 and _echo(p, row) for p in prior):
            break
        if related or repeated or row["start"] <= last+5:
            finish = max(finish, row["end"])
        cursor = max(cursor, row["end"])
        prior.append(row)
    return finish


def trace(lines: list[dict], first: float, last: float, left: float, right: float) -> dict:
    """Find a question/answer, repeated subject, or a recent line to verify."""
    clean = [s for s in lines if max(left, first-LOOKBACK) <= s["start"] < last+TAIL
             and s["end"] <= right and _useful(s)]
    before = [s for s in clean if s["start"] < first]
    choices = []
    for i, answer in enumerate(before):
        delay = max(0, first-answer["end"])
        if delay > 15:
            continue
        # A delayed laugh is plausible during silence, less so after a new exchange.
        if delay > 4 and any(s["start"] >= answer["end"] for s in before[i+1:]):
            continue
        if i and delay <= 3 and PIVOT.search(answer["text"].strip()) and answer["start"]-before[i-1]["end"] <= 4:
            choices.append((7-delay, before[i-1], answer, "pivot"))
        for setup in before[max(0, i-6):i]:
            # A short interjection entirely inside another line is not its payoff.
            if answer["end"] <= setup["end"]:
                continue
            gap = answer["start"]-setup["end"]
            echo = _echo(setup, answer)
            question = ("?" in setup["text"] and "?" not in answer["text"]
                        and setup["role"] != answer["role"] and -1 <= gap <= 7)
            if not (echo or question):
                continue
            if echo and not question and setup["role"] == answer["role"]:
                # Repetition by one speaker needs a change of meaning or a self-answer.
                if "?" not in setup["text"] and not re.search(
                        r"\b(?:не|нет|зато|только|наоборот|ничего|так сказать)\b", answer["text"], re.I):
                    continue
            weight = 5*echo + 4*question + (setup["role"] != answer["role"]) - delay*.45
            choices.append((weight, setup, answer, "echo" if echo else "exchange"))
    if choices:
        _, setup, answer, link = max(choices, key=lambda x: x[0])
    elif before and first-before[-1]["end"] <= 15:
        setup = answer = before[-1]
        link = "nearby"
    else:
        setup = answer = None
        link = "unknown"

    # A delayed explanation can itself identify the earlier setup.
    for row in clean:
        if not last <= row["start"] <= last+6:
            continue
        match = next((s for s in reversed(before) if _echo(s, row)), None)
        if match and (link in ("unknown", "nearby") or match["start"] < setup["start"]):
            setup, answer, link = match, row, "callback"
            break
    follow = []
    terms = (_words(setup) | _words(answer)) if setup else set()
    for row in clean:
        if row["start"] < last:
            continue
        relates = CONTINUATION.search(row["text"].strip()) or terms & _words(row)
        if row["start"] <= last+5 or relates:
            follow.append(row)
    self_answer = bool(setup and setup is not answer and setup["role"] == answer["role"]
                       and "?" in setup["text"] and "?" not in answer["text"]
                       and answer["start"]-setup["end"] <= 3 and link == "echo")
    return dict(link=link, self_answer=self_answer, speaker=answer["role"] if answer else None,
                setup=setup["start"] if setup else None,
                response=answer["start"] if answer else None,
                follow_end=max((r["end"] for r in follow), default=None))


def trusted(event: dict, confident: float) -> bool:
    """Respect manual verdicts even when the detector disagrees."""
    verdict = event.get("feedback")
    return verdict == "confirmed" or (
        verdict not in ("rejected", "uncertain") and event["score"] >= confident)


def priority_key(scene: dict, value: float | None = None) -> tuple:
    """Keep trusted laughs ahead of unverified reactions and dialogue-only scenes."""
    return (not scene.get("trusted_laugh", False),
            -(scene["score"] if value is None else value), scene["start"])
