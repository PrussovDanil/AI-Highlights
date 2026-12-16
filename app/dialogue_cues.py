"""Russian dialogue cues for review. No humor score is implied."""
import re

CONTRAST = re.compile(
    r"\b(?:зато|на самом деле|наоборот|так сказать|вместо этого|"
    r"не\b.{1,60}\b(?:а|но|просто|только)\b|не нравится|передумал)\b"
)
CORRECTION = re.compile(r"^(?:а не|но не|кроме|точнее|вернее)\b")
CANCEL = re.compile(r"^(?:я )?(?:не знаю|без понятия|понятия не имею|уже нет)\b")
STOP = {"просто", "только", "сейчас", "теперь", "очень", "давай", "блядь", "блять",
        "нахуй", "опять", "потом", "вроде", "вообще", "может", "здесь", "этого", "тебя", "меня", "тебе", "этот",
        "тоже", "надо", "если", "тогда", "было", "есть", "буду", "твой", "твои"}


def _stems(text: str) -> set[str]:
    return {w[:5] for w in re.findall("[а-я]{4,}", text) if w not in STOP}


def dialogue_cues(transcript: str) -> list[dict]:
    """Keep close repeated phrases only when a contrast or reversal accompanies them."""
    lines = [s.strip() for s in transcript.splitlines() if s.strip()]
    if len(transcript) > 1400 or len(lines) > 60:
        raise ValueError("Слишком большой блок диалога.")
    words = [re.sub(r"^(?:microphone|discord):\s*", "", s.casefold()).replace("ё", "е")
             for s in lines]
    result = []
    for i in range(1, len(lines)):
        text = words[i]
        start = i - 1
        if CORRECTION.search(text):
            cue = "correction"
        elif "?" in words[start] and CANCEL.search(text):
            cue = "reversal"
        elif CONTRAST.search(text):
            stems = _stems(text)
            # Prefer a request over an intervening short address or reaction.
            candidates = [j for j in range(max(0, i-5), i) if stems & _stems(words[j])]
            match = max(candidates, key=lambda j: (len(stems & _stems(words[j])),
                        "?" in words[j], len(words[j].split()) >= 3, j), default=None)
            if match is None:
                continue
            start = match
            cue = "echo"
        else:
            continue
        result.append(dict(start=start+1, end=i+1, unit="line", kind=cue,
                           dialogue=lines[start:i+1]))
    return result
