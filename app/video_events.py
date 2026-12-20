"""Matched video-only checks with an identical question on two clips."""
import argparse
import json
import re
import time
from dataclasses import asdict
from pathlib import Path

from app.inference import managed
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


def run(folder: Path, weights: Path) -> None:
    rows = json.loads((folder / "events.json").read_bytes())
    tasks = jobs(rows)

    def observe(sample: Sample, mode: str) -> None:
        with (folder / "events-thermal.jsonl").open("a", encoding="utf8") as log:
            print(json.dumps(dict(time=time.time(), mode=mode, **asdict(sample))), file=log)

    with (folder / "events.jsonl").open("x", encoding="utf8") as out:
        with monitor("gentle", 0, before_model=True, observe=observe) as check:
            with managed(check, engine, "qwen", weights) as worker:
                for index, n, text in tasks:
                    check()
                    result = worker(folder / f"{n}.rgb", False, text, 32)
                    result.pop("choice")
                    label = verdict(result["answer"])
                    row = dict(event=index, clip=n, verdict=label, expected=n == rows[index][0],
                               **result)
                    print(json.dumps(row), file=out, flush=True)
                    print(index, n, label, flush=True)
                    time.sleep(4)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("weights", type=Path)
    args = parser.parse_args()
    run(args.folder, args.weights)
