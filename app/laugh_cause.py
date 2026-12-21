"""Time-grounded hypotheses, never visual confirmation or speaker identification."""
import re

from app.laugh_context import _useful

_ACTION = re.compile(r"\b(?:промах\w*|промаза\w*|ультан\w*|сдох\w*|убил\w*|"
                     r"умер\w*|подорвал\w*|упал\w*|попал\w*|застрял\w*|"
                     r"не ожидал\w*|не успел\w*|не сработал\w*|[её]бнул\w*|"
                     r"раскидыва\w*|добил\w*|поставил\w*|второй|повторно)\b", re.I)
_GAME = re.compile(r"\b(?:ульт\w*|враг\w*|персонаж\w*|килл\w*|хп|кулака|раунд\w*|"
                   r"способност\w*|патрон\w*|прицел\w*|выстрел\w*|джамп\w*|стан(?:ы|ом|ами)?)\b", re.I)


def _before(s: dict, onset: float) -> dict | None:
    if s["end"] <= onset:
        return s
    words = [w for w in s.get("words", []) if s["start"] <= w["start"] < w["end"] <= onset
             and w.get("probability", 1) >= .5]
    if not words:
        return None
    return dict(s, end=words[-1]["end"], text=" ".join(w["word"].strip() for w in words))


def infer(lines: list[dict], group: list[dict], link: dict) -> dict:
    """Compare speech with the onset of the first laugh, not the loudest peak."""
    onset = min(e["start"] for e in group)
    reacting = {e["role"] for e in group if e["start"] <= onset+.35}
    clean = sorted((s for s in lines if s["role"] in ("microphone", "discord")
                    and s["start"] < s["end"] and _useful(s)), key=lambda s: s["end"])
    prior = [p for s in clean if s["start"] < onset and (p := _before(s, onset))
             and p["end"] >= onset-4 and _useful(p)]
    prior.sort(key=lambda s: s["end"])
    latest = prior[-1] if prior else None
    result = dict(kind="unknown", onset=onset, tracks=sorted(reacting),
                  speech=None, explanation=None, game_hint=None)
    for s in prior + [s for s in clean if onset <= s["start"] <= onset+6]:
        if _ACTION.search(s["text"]) and _GAME.search(s["text"]):
            if s["start"] >= onset:
                result["explanation"] = s["start"]
                break
            result["game_hint"] = s["start"]
    if (latest and latest["role"] not in reacting and latest["start"] == link.get("response")
            and re.search(r"[аеёиоуыэюяaeiou]", latest["text"], re.I)
            and link.get("link") in ("exchange", "echo", "pivot")
            and onset-latest["end"] <= 3
            and not any(s["start"] < onset < s["end"] and s["role"] != latest["role"]
                        for s in clean)):
        result.update(kind="dialogue", speech=latest["start"])
    for s in reversed(prior):
        question, _, answer = s["text"].rpartition("?")
        if (question and re.search(r"\w", answer) and result["speech"] is None
                and (re.search(r"\d", answer) or len(answer.split()) >= 3)):
            result.update(kind="self_answer", speech=s["start"])
            break
    if result["explanation"] is not None or result["game_hint"] is not None:
        result["kind"] = "mixed" if result["speech"] is not None else "game_report"
    return result
