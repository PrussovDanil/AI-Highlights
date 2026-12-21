"""Join adjacent cuts from one recording using evidence at their boundary."""
import re
from math import isfinite

from app.laugh_context import MAX_SCENE, _useful, _words, priority_key
from app.scoring import VOICES, _time

MAX_GAP = 8
_RESET = re.compile(r"^(?:другая тема|кстати|новый раунд|ладно забыли|забей)\b", re.I)


def _bridge(left: float, right: float, speech: list[dict]) -> str | None:
    before = [s for s in speech if left-5 <= s["start"] < left]
    after = [s for s in speech if right <= s["start"] < right+5]
    if any(_RESET.search(s["text"].strip()) for s in speech if s["start"] >= left):
        return None
    for q in before:
        if "?" not in q["text"]:
            continue
        for answer in speech:
            if (answer["role"] == q["role"] or answer["start"] < left-.5
                    or answer["start"] <= q["start"] or answer["start"] > q["end"]+3):
                continue
            # A second ASR window can reveal the end of a cut-off self-answer.
            if (left < q["end"] and re.search(r"\?\s*\w", q["text"])
                    and any(s["role"] == answer["role"] and s["start"] >= q["end"]-.5
                            and s["start"] <= q["end"]+4 and s["end"] >= right-.5
                            for s in speech)):
                return "ответ и реакция проходят через стык"
            if (answer["end"] >= right and "?" not in answer["text"]
                    and _words(q) & _words(answer)):
                return "в ответе повторяется ключевое слово вопроса"
    for x in before:
        for y in after:
            if (x["text"].casefold() != y["text"].casefold()
                    and y["start"] - x["end"] <= 6 and len(_words(x) & _words(y)) >= 2):
                return "продолжение фразы по двум ключевым словам"
    return None


def join_related(scenes: list[dict], segments: list[dict], *,
                 blocked: tuple[tuple[float, float], ...] = ()) -> list[dict]:
    """Preserve both peaks and the intervening footage. Never cross an excluded gap."""
    result = []
    for scene in sorted(scenes, key=lambda x: x["start"]):
        start, end = scene["start"], scene["end"]
        if not (0 <= start < end and isfinite(end)):
            raise ValueError("Invalid scene bounds")
        if not result:
            result.append(scene)
            continue
        prev = result[-1]
        cut = prev["end"]
        if (not 0 <= start-cut <= MAX_GAP or end-prev["start"] > MAX_SCENE
                or prev.get("source") != scene.get("source")
                or any(a < start and b > cut for a, b in blocked)):
            result.append(scene)
            continue
        speech = [s for s in segments if s.get("role") in VOICES
                  and max(prev["start"], cut-5) <= s["start"] < s["end"] <= end
                  and s["start"] < start+5 and _useful(s)]
        reason = _bridge(cut, start, speech)
        if not reason:
            result.append(scene)
            continue
        lead = min((prev, scene), key=priority_key)
        def both(key: str) -> list:
            return prev.get(key, []) + scene.get(key, [])
        parts = [*prev.get("parts", [(prev["start"], cut, prev["peak"])]),
                 *scene.get("parts", [(start, end, scene["peak"])])]
        merged = dict(lead, start=prev["start"], end=end, parts=parts,
                      laugh_context=both("laugh_context"),
                      reasons=[f"{_time(cut)} — {reason}."] + both("reasons"),
                      doubts=both("doubts"))
        if "lines" in merged:
            unique = {(s["start"], s["end"], s["role"], s["text"]): s for s in segments
                      if prev["start"] <= s["start"] < end and s.get("role") in VOICES}
            merged["lines"] = [unique[key] for key in sorted(unique)]
        result[-1] = merged
    return result
