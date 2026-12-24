"""Time-aligned cues for comparing identical speech with video and game audio."""
from collections.abc import Callable
from math import isfinite

from app.game_evidence import HALF, MIN_SCORE
from app.sounds import GAME

INSTRUCTION = """video — движение и вспышки, audio — вероятные звуки A3.
Время относительно реакции в секундах. Это слабые признаки, они не
устанавливают цель, попадание, победу или причину смеха. Отсутствие
признака не доказывает тишину или бездействие. Проверяй связь с речью."""


def audio_events(bands: list[dict], start: float, end: float) -> list[dict]:
    """Merge overlapping positive YAMNet patches within the video interval."""
    if not isfinite(start) or not isfinite(end) or not start < end:
        raise ValueError("Invalid interval")
    spans: dict[str, list] = {}
    previous = float("-inf")
    for band in bands:
        t, scores = band["at"], band["scores"]
        if not isfinite(t) or t <= previous or scores.keys() != GAME.keys():
            raise ValueError("Invalid game patch")
        previous = t
        for name, score in scores.items():
            if not 0 <= score <= 1:
                raise ValueError("Invalid score")
            if score < MIN_SCORE or not start <= t <= end:
                continue
            group = spans.setdefault(name, [])
            a, b = max(t - HALF, start), min(t + HALF, end)
            if group and a <= group[-1][1] + 1e-6:
                group[-1][1] = b
            else:
                group.append([a, b])
    return sorted((dict(start=round(a, 2), end=round(b, 2), signal=name)
                   for name, group in spans.items() for a, b in group),
                  key=lambda row: row["start"])


def augment(chat: Callable, signals: dict) -> Callable:
    if not signals or signals.keys() - {"video", "audio"}:
        raise ValueError("Invalid modality")
    for events in signals.values():
        for row in events:
            if (row.keys() != {"start", "end", "signal"}
                    or not isfinite(row["start"]) or not isfinite(row["end"])
                    or row["start"] >= row["end"]):
                raise ValueError("Invalid signal")

    def call(prompt: str, body: dict, schema: dict) -> dict:
        prompt = prompt.replace("Опирайся только на речь", "Учитывай речь и доступные признаки")
        return chat(prompt + "\n" + INSTRUCTION, {**body, **signals}, schema)

    return call
