"""Matched video-only checks with an identical question on two clips."""
import argparse
import json
import re
import time
from dataclasses import asdict
from pathlib import Path

from app.inference import managed
from app.game_profiles import GameProfile, event_prompt
from app.settings import load_settings
from app.resources import Sample, monitor
from app.video_motion import engine


def verdict(answer: str) -> str:
    match = re.match(r"^\s*(yes|no|unknown)\b", answer, re.I)
    return match[1].lower() if match else "unknown"


def jobs(rows: list) -> list[tuple[int, int, str]]:
    result = []
    for index, (positive, negative, question, _) in enumerate(rows):
        if (type(positive) is not int or type(negative) is not int or positive == negative
                or not isinstance(question, str) or not question.strip() or len(question) > 300):
            raise ValueError("Invalid event pair")
        prompt = ("Check only the visible video. " + question +
                  " Answer YES if clearly visible, NO if absent, UNKNOWN if unclear. "
                  "Start with the verdict, then give one short visual detail.")
        pair = [(index, n, prompt) for n in (positive, negative)]
        result.extend(pair[::-1] if index % 2 else pair)
    if not result:
        raise ValueError("Empty benchmark")
    return result


def alternatives(rows: list) -> list[tuple[list[int], str]]:
    """Use both clips' events and a third event, with rotating letter keys."""
    ids = [row[0] for row in rows]
    if len(ids) < 3 or len(set(ids)) != len(ids) or sorted(ids) != sorted(r[1] for r in rows):
        raise ValueError("Each video must be positive and negative once")
    result = []
    for i, (a, b, _, _) in enumerate(rows):
        other = next(ids[(i+j) % len(ids)] for j in range(4, 4+len(ids))
                     if ids[(i+j) % len(ids)] not in (a, b))
        keys = [a, b, other]
        keys = keys[i % 3:] + keys[:i % 3]
        lines = [f"{letter}. {rows[ids.index(n)][2]}" for letter, n in zip("ABC", keys)]
        text = ("Watch the video. Which ONE question has a clearly visible YES answer?\n"
                + "\n".join(lines) + "\nD. None or insufficient information."
                "\nReply with just one letter A, B, C or D.")
        result.append((keys, text))
    return result


def decode(answer: str, keys: list[int]) -> int | None:
    match = re.fullmatch(r"\s*([ABC])[.)]?\s*", answer, re.I)
    return keys["ABC".index(match[1].upper())] if match else None


def profile_tasks(folder: Path, profile: GameProfile) -> list[tuple[int, int, str]]:
    cases = json.loads((folder / "inputs.json").read_bytes())
    if not isinstance(cases, list) or not cases:
        raise ValueError("Expected a nonempty list of clips")
    ids = set()
    tasks = []
    for i, case in enumerate(cases):
        n = case.get("id") if isinstance(case, dict) else None
        if type(n) is not int or n in ids:
            raise ValueError("Expected unique integer IDs")
        ids.add(n)
        tasks.append((i, n, event_prompt(profile)))
    return tasks


SITUATIONS = ("combat", "travel", "menu", "waiting", "death", "unknown")
SITUATION_PROMPT = """Which situation is visible in this gameplay video?
A. Active combat with attacks or explosions.
B. Movement or riding a zipline without combat.
C. Menu, item selection or results screen.
D. Waiting without combat.
E. A player is visibly killed.
F. Unclear.
Reply only with one letter A to F."""


def situation(answer: str) -> str:
    letter = answer.strip().upper().rstrip(".)")
    return SITUATIONS["ABCDEF".index(letter)] if re.fullmatch("[A-F]", letter) else "unknown"


def run(folder: Path, weights: Path, *, multiple: bool = False,
        profile: GameProfile | None = None, two_stage: bool = False) -> None:
    if two_stage and profile is None:
        raise ValueError("--two-stage requires --game")
    if profile is not None:
        if multiple:
            raise ValueError("Choose one video mode")
        tasks = profile_tasks(folder, profile)
        prefix = f"game-{profile.name}"
        if two_stage:
            prefix += "-staged"
    else:
        rows = json.loads((folder / "events.json").read_bytes())
        tasks = jobs(rows)
        choices = alternatives(rows) if multiple else []
        prefix = "events-multi" if multiple else "events"

    def observe(sample: Sample, mode: str) -> None:
        with (folder / f"{prefix}-thermal.jsonl").open("a", encoding="utf8") as log:
            print(json.dumps(dict(time=time.time(), mode=mode, **asdict(sample))), file=log)

    with (folder / f"{prefix}.jsonl").open("x", encoding="utf8") as out:
        with monitor("gentle", 0, before_model=True, observe=observe) as check:
            with managed(check, engine, "qwen", weights) as worker:
                for index, n, text in tasks:
                    if multiple:
                        keys, text = choices[index]
                    check()
                    path = folder / f"{n}.rgb"
                    if two_stage:
                        first = worker(path, False, SITUATION_PROMPT, 8)
                        scene = situation(first["answer"])
                        if scene not in ("combat", "death"):
                            row = dict(game_profile=profile.name, clip=n, situation=scene,
                                       first=first, checked=False, hypothesis="unknown",
                                       options=profile.events, answer=None)
                            print(json.dumps(row), file=out, flush=True)
                            time.sleep(4)
                            continue
                        time.sleep(4)
                        check()
                    result = worker(path, False, text, 32)
                    if two_stage:
                        result.update(first=first, situation=scene, checked=True)
                    result.pop("choice")
                    label = verdict(result["answer"])
                    if multiple:
                        selected = decode(result["answer"], keys)
                        result.update(keys=keys, selected=selected, exact=selected == n)
                        label = ("unknown" if selected is None else
                                 "yes" if selected == rows[index][0] else "no")
                    if profile is not None:
                        selected = decode(result["answer"], [0, 1, 2])
                        label = profile.events[selected] if selected is not None else "unknown"
                        row = dict(game_profile=profile.name, clip=n, hypothesis=label,
                                   options=profile.events, **result)
                    else:
                        row = dict(event=index, clip=n, verdict=label, expected=n == rows[index][0],
                                   **result)
                    print(json.dumps(row), file=out, flush=True)
                    print(index, n, label, flush=True)
                    time.sleep(4)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("weights", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--multiple", action="store_true")
    mode.add_argument("--game", nargs="?", const="", help="Use configured game or override by ID")
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument("--two-stage", action="store_true")
    args = parser.parse_args()
    try:
        game = None if args.game is None else load_settings(args.config, game=args.game or None).game
        run(args.folder, args.weights, multiple=args.multiple, profile=game, two_stage=args.two_stage)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
