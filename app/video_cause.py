"""Compare the same local dialogue with and without a six-second video."""
import argparse
import json
import time
from dataclasses import asdict
from pathlib import Path

from app.video_motion import engine, managed, monitor, Sample


def prompt(lines: list[str], focused: bool = False) -> str:
    if not isinstance(lines, list) or not 1 <= len(lines) <= 12 or any(
            not isinstance(x, str) or not x.strip() or len(x) > 150 or "<|" in x for x in lines):
        raise ValueError("Invalid dialogue")
    if focused:
        turns = "\n".join(f"{i}. {line}" for i, line in enumerate(lines, 1))
        return ("Gaming chat in Russian. Times relative to a possible laugh at 0 seconds. "
                "M and Д are speakers.\n" + turns +
                "\nWhich line BEFORE 0 best explains the reaction? Answer with the line number "
                "and one short sentence explaining the joke in Russian. If unclear answer 0.")
    return ("В игровой записи в момент 0 возможен смех. М — микрофон, Д — Discord, "
            "время в секундах от реакции. Если приложено видео, оно от −4,5 до +1,5 с. "
            "Что могло вызвать смех? Назови конкретную причину и подтверждающую реплику "
            "или видимое действие. Если данных мало, ответь «неясно». Не выдумывай. "
            "До 30 слов по-русски. Расшифровка может содержать ошибки:\n" + "\n".join(lines))


def run(folder: Path, weights: Path, *, focused: bool = False) -> None:
    prefix = "cause-line" if focused else "cause"
    rows = json.loads((folder / "dialogues.json").read_bytes())
    jobs = {}
    for row in rows:
        n = row["id"]
        if type(n) is not int or n in jobs:
            raise ValueError("Expected unique integer IDs")
        jobs[n] = prompt(row["lines"], focused)
    if not jobs:
        raise ValueError("No cases")

    def observe(sample: Sample, mode: str) -> None:
        with (folder / f"{prefix}-thermal.jsonl").open("a", encoding="utf8") as log:
            print(json.dumps(dict(time=time.time(), mode=mode, **asdict(sample))), file=log)

    with (folder / f"{prefix}.jsonl").open("x", encoding="utf8") as out:
        with monitor("gentle", 0, before_model=True, observe=observe) as check:
            with managed(check, engine, "qwen", weights) as worker:
                for n, text in jobs.items():
                    for video in (False, True):
                        check()
                        result = worker(folder / f"{n}.rgb" if video else None, False, text,
                                        64 if focused else 96)
                        result.pop("choice")
                        print(json.dumps(dict(id=n, video=video, **result), ensure_ascii=False),
                              file=out, flush=True)
                        print(n, video, result["peak_mib"], flush=True)
                        time.sleep(4)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("weights", type=Path)
    parser.add_argument("--focused", action="store_true")
    args = parser.parse_args()
    run(args.folder, args.weights, focused=args.focused)
