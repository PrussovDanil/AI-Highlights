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


_LOSS = re.compile(r"\b(?:меня (?:убил\w*|добил\w*|размотал\w*|снес\w*)|"
                   r"я (?:умер\w*|сдох\w*)|фраг\w* (?:укра\w*|забра\w*))\b", re.I)


def _comment(lines: list[dict], at: float, onset: float) -> float | None:
    """A spoken reference to a loss is supporting context, not a causal label."""
    for s in sorted(lines, key=lambda x: x["start"]):
        if (s["role"] not in ("microphone", "discord") or s.get("review")
                or not at <= s["start"] < s["end"] or s["start"] > onset+6):
            continue
        text = s["text"]
        if s["end"] > onset+6:
            text = " ".join(w["word"].strip() for w in s.get("words", [])
                            if s["start"] <= w["start"] < w["end"] <= onset+6
                            and w.get("probability", 1) >= .5)
        if _LOSS.search(text.replace("ё", "е")):
            return s["start"]
    return None


def attach(cause: dict, answers: list[str], start: float, *,
           game: str = "general", rgb: bytes | None = None,
           lines: list[dict] | None = None) -> dict:
    if len(answers) != 2 or any(a not in EVENTS for a in answers):
        raise ValueError("Invalid observations")
    if not 0 <= start <= cause["onset"] < start+FRAMES/FPS:
        raise ValueError("Laugh outside visual window")
    event = answers[0] if answers[0] == answers[1] else "unknown"
    visual = dict(start=start, end=start+FRAMES/FPS, event=event,
                  votes=answers, cause_confirmed=False)
    if game == "deadlock" and rgb is not None:
        from app.deadlock_hud import respawn

        panel = respawn(rgb, start, cause["onset"])
        visual["respawn"] = panel
        visual["death_candidate"] = panel["state"] == "before"
        visual["corroborated"] = visual["death_candidate"] and event == "death"
        if visual["death_candidate"]:
            visual["lead_seconds"] = round(cause["onset"]-panel["at"], 3)
            visual["within_one_frame"] = visual["lead_seconds"] <= 1/FPS
            visual["comment_at"] = _comment(lines or [], panel["at"], cause["onset"])
    return dict(cause, visual=visual)
