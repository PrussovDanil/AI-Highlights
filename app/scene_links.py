"""Join adjacent cuts from one recording using evidence at their boundary."""
import re
from math import isfinite

from app.laugh_context import MAX_SCENE, _useful, _words, priority_key
from app.scoring import VOICES, _time

MAX_GAP = 8


def restore_setups(selected: list[dict], candidates: list[dict], *,
                   blocked: tuple[tuple[float, float], ...] = ()) -> list[dict]:
    """Recover a lead-in from overlapping ASR windows after ranking one recording."""
    result = []
    for scene in selected:
        a, b = scene["start"], scene["end"]
        if not 0 <= a < b or not isfinite(b) or b-a > MAX_SCENE:
            raise ValueError("Invalid scene bounds")
        opening = [s for s in scene["lines"] if s["role"] in VOICES and _useful(s)
                   and a <= s["start"] < a+5 and s["end"] <= b]
        best = a
        prefix = []
        for other in candidates:
            left = other["start"]
            if (scene.get("source") != other.get("source")
                    or not max(0, a-25, b-MAX_SCENE) <= left < best
                    or not a-6 <= other["peak"] < a < other["end"]
                    or not other.get("trusted_laugh")
                    or any(x < a and y > left for x, y in blocked)
                    or any(s["start"] < a and s["end"] > left for s in selected)):
                continue
            prior = [s for s in other["lines"] if s["role"] in VOICES and _useful(s)
                     and left <= s["start"] < s["end"] <= a]
            if any(_RESET.search(s["text"].strip()) for s in prior + opening):
                continue
            if any(x["start"] <= left+5 and x["end"] <= other["peak"]
                   and x["text"].casefold() != y["text"].casefold()
                   and len(_words(x) & _words(y)) >= 2 for x in prior for y in opening):
                best = left
                prefix = [s for s in other["lines"] if left <= s["start"] < s["end"] <= a]
        if best < a:
            result.append(dict(scene, start=best, original_start=a,
                               lines=sorted(prefix + scene["lines"], key=lambda s: s["start"])))
        else:
            result.append(scene)
    return result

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
