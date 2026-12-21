"""Opt-in offline visual evidence for a laugh. No changes to the ranking."""
import re
import subprocess
import time
from math import isfinite
from pathlib import Path
from typing import Callable

from app.video_motion import FPS, FRAMES, HEIGHT, WIDTH

EVENTS = {
    "death": "The camera player's character dies or enters the death screen.",
    "attack": "The camera player visibly attacks or casts an ability in combat.",
    "travel": "The player moves or rides a zipline without attacking.",
    "menu": "A shop, scoreboard or menu dominates the screen.",
    "unknown": "Other, unclear, no clear action or insufficient visual evidence.",
}


def window(start: float, end: float, onset: float) -> float:
    duration = FRAMES / FPS
    if not (0 <= start <= onset < end and isfinite(end) and end-start >= duration):
        raise ValueError("Invalid laugh window")
    return max(start, min(onset-4.5, end-duration))


def extract(clip: Path, offset: float, target: Path) -> None:
    if not isfinite(offset) or offset < 0:
        raise ValueError("Invalid offset")
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n", "-threads", "1",
                    "-ss", str(offset), "-i", str(clip), "-an", "-filter_threads", "1",
                    "-vf", f"fps={FPS},scale={WIDTH}:{HEIGHT}:flags=area,format=rgb24",
                    "-frames:v", str(FRAMES), "-threads", "1", "-f", "rawvideo", str(target)],
                   check=True, timeout=60)
    if target.stat().st_size != FRAMES*WIDTH*HEIGHT*3:
        raise ValueError("Incomplete video window")


def observe(path: Path, worker: Callable, checkpoint: Callable) -> list[str]:
    keys = list(EVENTS)
    answers = []
    for order in (keys, keys[2:]+keys[:2]):
        checkpoint()
        prompt = ("Which event is most clearly visible in this gameplay clip? "
                  "If several occur, prefer player death, then attack. Reply only A-E.\n")
        prompt += "\n".join(f"{letter}. {EVENTS[k]}" for letter, k in zip("ABCDE", order))
        reply = worker(path, False, prompt, 8)["answer"].strip().upper()
        answers.append(order[ord(reply[0])-65] if re.fullmatch(r"[A-E][.)]?", reply) else "unknown")
        time.sleep(4)
    return answers


def attach(cause: dict, answers: list[str], start: float) -> dict:
    if len(answers) != 2 or any(a not in EVENTS for a in answers):
        raise ValueError("Invalid observations")
    if not 0 <= start <= cause["onset"] < start+FRAMES/FPS:
        raise ValueError("Laugh outside visual window")
    event = answers[0] if answers[0] == answers[1] else "unknown"
    return dict(cause, visual=dict(start=start, end=start+FRAMES/FPS, event=event,
                                   votes=answers, cause_confirmed=False))
