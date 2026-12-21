"""Local visual second opinion for a full recording and its scenes.json."""
import argparse
from contextlib import nullcontext
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable

from app.inference import managed
from app.resources import monitor
from app.video_motion import engine, FRAMES, FPS
from app.visual_cause import attach, extract, observe, window


def analyze(source: Path, scenes: list[dict], output: Path, game: str,
            check: Callable, worker: Callable | None) -> None:
    """Write one record per reaction. Input times refer to the original video."""
    if not source.is_file() or not scenes or (worker is None and game != "deadlock"):
        raise ValueError("Expected a recording, scenes and a supported detector")
    with output.open("x", encoding="utf8") as stream, TemporaryDirectory(dir=output.parent) as tmp:
        for i, scene in enumerate(scenes, 1):
            for j, link in enumerate(scene.get("laugh_context", []), 1):
                cause = link["cause"]
                onset = cause["onset"]
                result = dict(scene=i, reaction=j, onset=onset)
                if not 0 <= scene["start"] <= onset < scene["end"]:
                    raise ValueError("Invalid scene or laugh time")
                if scene["end"]-scene["start"] < FRAMES/FPS:
                    result["skip"] = "short_window"
                else:
                    start = window(scene["start"], scene["end"], onset)
                    path = Path(tmp)/f"{i}-{j}.rgb"
                    check()
                    extract(source, start, path)
                    votes = observe(path, worker, check) if worker else ["unknown"]*2
                    result["model_used"] = worker is not None
                    result["evidence"] = attach(cause, votes, start, game=game,
                                                rgb=path.read_bytes(), lines=scene.get("segments"))
                    path.unlink()
                print(json.dumps(result, ensure_ascii=False, allow_nan=False), file=stream, flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Проверить события рядом со смехом")
    parser.add_argument("source", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--game", choices=("general", "deadlock"), default="general")
    parser.add_argument("--weights", type=Path, help="Включить Qwen из локального каталога")
    args = parser.parse_args()
    if not args.weights and args.game != "deadlock":
        parser.error("Без модели доступен только профиль deadlock")
    report = json.loads(args.report.read_bytes())
    links = [link for s in report["scenes"] for link in s.get("laugh_context", [])]
    if not links:
        parser.error("В отчёте нет реакций")
    if any("cause" not in link for link in links):
        parser.error("Нужен отчёт с причинами смеха, обновите его через app.highlights")
    if args.output.exists() or not args.source.is_file():
        parser.error("Укажите существующий исходник и новый путь для отчёта")
    with monitor("gentle", 0, before_model=True) as check:
        session = managed(check, engine, "qwen", args.weights) if args.weights else nullcontext()
        with session as worker:
            analyze(args.source, report["scenes"], args.output, args.game, check, worker)


if __name__ == "__main__":
    main()
