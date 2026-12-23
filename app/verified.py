"""Verify proposed dialogue roles before adding separate earlier context."""
import re
from collections.abc import Callable
from math import isfinite

from app import multipass as mp
from app.expectation_stages import _ask
from app.modal_cause import CLASSES
from app.speech_facts import words

LIMIT = 320
TOKENS = 640
ROLES = ("goal", "action", "outcome", "missed")
CHECK = mp.COMMON + """
Проверь предложенные цитаты по смыслу в этом эпизоде. Для каждой верни
yes только при явном подтверждении, no если неверна, unknown при сомнении.
goal — явное намерение A1, action — совершённое действие A1, outcome —
фактический результат, missed — несостоявшаяся возможность. Не путай цель
и результат даже при обратном порядке. Вопрос, чужое предположение,
односложный ответ или упоминание прошлой игры не доказывают исход."""
DETAIL = mp.LINK.replace("до 10 слов", "до 30 слов") + """
earlier — возможная предыстория. Выбирай ref из текущей сцены.
В contrast сопоставь конкретную цель и результат или напиши ?.
В why закончи объяснение целым предложением. Не повторяй название категории."""


def history(tracks: dict, onset: float, boundary: float, seconds: int) -> list[dict]:
    """Clip earlier ASR by word times and keep the original scene unchanged."""
    if (seconds not in (30, 60) or not isfinite(onset) or not isfinite(boundary)
            or not 0 <= boundary < onset or set(tracks) != {"microphone", "discord"}):
        raise ValueError("Invalid context")
    rows = []
    for channel, track in tracks.items():
        for segment in track["segments"]:
            if segment["role"] != channel:
                raise ValueError("Channel mismatch")
            if segment["review"]:
                continue
            selected = [w for w in segment["words"]
                        if onset - seconds <= w["start"] < w["end"] <= boundary]
            if selected:
                rows.append(dict(at=round(selected[0]["start"] - onset, 3), channel=channel,
                                 text="".join(w["word"] for w in selected).strip()))
    return sorted(rows, key=lambda r: r["at"])


def verify(chat: Callable, source: dict, roles: dict) -> dict:
    phrases = source["phrases"]
    if set(roles) != set(ROLES):
        raise ValueError("Missing roles")
    proposed = {k: [ref, phrases[ref]] for k, ref in roles.items() if ref != "0"}
    verdict = _ask(chat, CHECK, dict(**source, proposed=proposed),
                   **{k: ["yes", "no", "unknown"] for k in ROLES})
    accepted, rejected = {}, {}
    for role, (ref, (speaker, _, phrase)) in proposed.items():
        text = " ".join(words(phrase))
        if role != "outcome" and speaker != "A1":
            reason = "speaker"
        elif len(text.split()) < 2:
            reason = "short"
        elif role in ("action", "outcome") and re.search(
                r"\b(можно было|надо было|мог(?:ла|ли)? бы|если бы)\b", text):
            reason = "hypothetical"
        elif role in ("action", "outcome") and ref == roles["missed"]:
            reason = "conflict"
        elif role == "missed" and ref in (roles["action"], roles["outcome"]):
            reason = "conflict"
        elif role == "outcome" and re.search(r"\b(целился|целилась|хотел|хотела)\b", text):
            reason = "intention"
        elif role == "missed" and ref == roles["goal"]:
            reason = "conflict"
        elif verdict[role] != "yes":
            reason = verdict[role]
        else:
            accepted[role] = ref
            continue
        rejected[role] = reason
    return dict(accepted=accepted, rejected=rejected, verdict=verdict)


def explain(chat: Callable, source: dict, roles: dict, earlier: list[dict],
            terms: dict[str, str]) -> dict:
    phrases = source["phrases"]
    body = dict(phrases=phrases)
    hints = source["terms"].copy()
    if earlier:
        extra = mp.evidence(earlier, terms)
        body["earlier"] = list(extra["phrases"].values())
        hints.update(extra["terms"])
    if hints:
        body["terms"] = hints
    body["roles"] = {k: [ref, phrases[ref]] for k, ref in roles.items() if ref != "0"}
    result = _ask(chat, DETAIL, body, text_limit=LIMIT, contrast=[],
                  ref=["0", *phrases], why=[], cause=list(CLASSES))
    if result["ref"] == "0":
        result["cause"] = "unknown"
    return result
