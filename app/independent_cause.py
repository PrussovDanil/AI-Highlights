"""Blind, independent questions about a reaction. No ranking changes."""
from collections.abc import Callable

from app.expectation_stages import COMMON, _ask
from app.staged_dialogue import _sources

QUESTIONS = {
    "game": "Есть ли конкретное смешное событие в текущей игре? Рассказ игрока "
            "о только что случившемся допустим. Обычная стрельба и сам смех не доказательство.",
    "speech": "Если убрать текущую игру, смешна ли сама реплика или рассказ? "
              "Отличай самостоятельную шутку от описания действия.",
    "adds": "Есть ли подкол, ирония или игра слов, которые делают смешным именно "
            "текущее действие? Простой комментарий или возглас не добавляет шутку.",
}
INSTRUCTION = (" Объясни ответ в reason. yes или no при наличии опоры, иначе unknown. "
               "Уверенность в ответе high только при прямом свидетельстве, иначе low.")
TURN = COMMON + " Какова цель игрока и что произошло на деле? Учитывай пояснения после реакции. " \
       "Для неизвестных частей пиши ? и 0. Не додумывай."


def classify(answers: dict) -> tuple[str, bool]:
    """Use positive evidence only. Confidence describes the model's self-report."""
    positive = {k for k in QUESTIONS if answers[k]["answer"] == "yes"
                and answers[k]["ref"] != "0"}
    if "adds" in positive or {"game", "speech"} <= positive:
        cause = "both"
    elif positive:
        cause = next(iter(positive))
    else:
        return "unknown", False
    return cause, all(answers[k]["confidence"] == "high" for k in positive)


def analyze(chat: Callable, payload: dict, observations: list[dict]) -> dict:
    target = _sources(payload, observations)
    refs = ["0", *target]
    lines = [key for key in refs if key == "0" or key.startswith("L")]
    answers = {}
    for key, question in QUESTIONS.items():
        answers[key] = _ask(chat, COMMON + "\n" + question + INSTRUCTION,
                            dict(target=target), reason=[], ref=refs if key == "game" else lines,
                            answer=["yes", "no", "unknown"], confidence=["high", "low"])
    turn = _ask(chat, TURN, dict(target=target), goal=[], goal_ref=refs,
                outcome=[], outcome_ref=refs)
    cause, high = classify(answers)
    return dict(answers=answers, turn=turn, cause=cause, high=high, cause_confirmed=False)
