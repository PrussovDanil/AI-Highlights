"""Local visual second opinion for a full recording and its scenes.json."""
import argparse
from contextlib import nullcontext
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable

from app.inference import managed
from app.deadlock_sequences import sequence
from app.resources import monitor
from app.video_motion import engine, FRAMES, FPS
from app.visual_cause import attach, extract, observe, window


def analyze(source: Path, scenes: list[dict], output: Path, game: str,
            check: Callable, worker: Callable | None, *, hud: bool = False,
            player_at: float | None = None, player_row: int = 1) -> None:
    """Write one record per reaction. Input times refer to the original video."""
    if not source.is_file() or not scenes or (worker is None and game != "deadlock"):
        raise ValueError("Expected a recording, scenes and a supported detector")
    reference = None
    if hud or player_at is not None:
        if game != "deadlock":
            raise ValueError("Detailed HUD requires Deadlock")
        from app.deadlock_actions import enrich, name_mask, sample
        if player_at is not None:
            check()
            reference = name_mask(sample(source, player_at, 1)[0], player_row)
            if reference is None:
                raise ValueError("Не удалось прочитать образец ника в ленте")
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
                    if hud or reference is not None:
                        check()
                        enrich(result["evidence"]["visual"], sample(source, start), onset, reference)
                    if game == "deadlock":
                        result["sequence"] = sequence(result["evidence"], scene.get("segments", []))
                print(json.dumps(result, ensure_ascii=False, allow_nan=False), file=stream, flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Проверить события рядом со смехом")
    parser.add_argument("source", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--game", choices=("general", "deadlock"), default="general")
    parser.add_argument("--weights", type=Path, help="Включить Qwen из локального каталога")
    parser.add_argument("--hud", action="store_true", help="Проверять значки Deadlock в 720p")
    parser.add_argument("--player-at", type=float, help="Секунда с собственным фрагом в ленте")
    parser.add_argument("--player-row", type=int, choices=range(1, 6), default=1,
                        help="Строка образца ника сверху, начиная с 1")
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
            analyze(args.source, report["scenes"], args.output, args.game, check, worker,
                    hud=args.hud, player_at=args.player_at, player_row=args.player_row)


if __name__ == "__main__":
    main()
