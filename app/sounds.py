"""Local audio event candidates from YAMNet, separate from speech recognition."""

import argparse
import csv
import hashlib
import json
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import asdict
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable

from app.audio import RATE
from app.events import Event, write_event
from app.inference import managed
from app.resources import ResourceError, monitor, unchecked
from app.settings import ConfigError, Laughter, Settings, load_settings
from app.sound_review import write_review
from app.speech_input import SpeechInputError, load_window

MODEL = "d3835ffbbd4a1bb3e777f0ca217b5007907f5171dd5d17c4236b95b2af8f908e"
LABELS = "cdf24d193e196d9e95912a2667051ae203e92a2ba09449218ccb40ef787c6df2"
HOP = 7680
WIDTH = 15360
# 96 mel frames, 10 ms apart, with a 25 ms analysis window.
INPUT = 15600
VOICE = {
    "laughter": (13, 14, 15, 16, 17, 18),
    "shout": (6, 7, 8, 9, 10, 11, 61),
    "gasp": (39,),
    "groan": (23, 33),
}
GAME = {
    "explosion": (420, 426, 430),
    "impact": (454, 460, 463, 478),
    "glass": (435, 437, 464),
    "footsteps": (48,),
    "alarm": (382, 390, 391, 393, 394),
    "beep": (475,),
    "gunfire": (421, 423),
}


class SoundError(RuntimeError):
    pass


def init_model(threads: int) -> tuple[Any, list[str]]:
    import onnxruntime as ort

    root = Path("models/yamnet")
    model = root / "yamnet.onnx"
    labels = root / "yamnet_class_map.csv"
    for path, expected in ((model, MODEL), (labels, LABELS)):
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise SoundError("Проверьте версию модели и таблицы классов в models/yamnet.")
    with labels.open(encoding="utf-8", newline="") as stream:
        names = [row["display_name"] for row in csv.DictReader(stream)]
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
    return session, names


@contextmanager
def _yamnet(threads: int):
    session, names = init_model(threads)
    yield lambda part: names if part is None else session.run(["output_0"], {"waveform": part})[0]


def frames(session: Any, audio: Any, checkpoint: Callable[[], None] = unchecked) -> Any:
    return _batches(lambda part: session.run(["output_0"], {"waveform": part})[0], audio, checkpoint)


def _batches(compute: Callable, audio: Any, checkpoint: Callable[[], None] = unchecked) -> Any:
    import numpy as np

    # Advance by whole hops. Reuse the receptive field at each batch boundary.
    count = 1 + (max(0, len(audio) - INPUT) + HOP - 1) // HOP
    blocks = []
    for first in range(0, count, 50):
        size = min(50, count - first)
        end = (first + size - 1) * HOP + INPUT
        part = audio[first * HOP:end]
        checkpoint()
        try:
            scores = compute(part)
        except ResourceError:
            raise
        except Exception:
            raise SoundError("Ошибка вычисления YAMNet.") from None
        # ONNX padding can emit one extra patch at an exact hop boundary.
        if scores.shape not in ((size, 521), (size + 1, 521)) or not np.isfinite(scores).all():
            raise SoundError("Неожиданный результат YAMNet.")
        blocks.append(scores[:size])
    return np.concatenate(blocks)


def candidates(
    scores: Any, names: list[str], role: str, obs: int, origin: Fraction,
    length: int, threshold: float, laughter: Laughter | None = None,
) -> list[dict]:
    categories = GAME if role == "game" else VOICE
    events = []
    for category, indices in categories.items():
        limits = laughter if category == "laughter" else None
        cutoff = limits.candidate if limits else threshold
        current = None
        for i, row in enumerate(scores):
            label = max(indices, key=lambda k: row[k])
            score = float(row[label])
            if score < cutoff:
                current = None
                continue
            start = float(origin + Fraction(i * HOP, RATE))
            end = float(origin + Fraction(min(length, i * HOP + WIDTH), RATE))
            if current is None:
                current = dict(role=role, obs=obs, category=category, start=start, score=-1)
                events.append(current)
            current["end"] = end
            if score > current["score"]:
                current.update(score=score, peak=(start + end) / 2, label=names[label])
                if limits:
                    current["tier"] = "confident" if score >= limits.confident else "candidate"
    return events


def run(manifest: Path, settings: Settings, start: int, seconds: int, threshold: float,
        checkpoint: Callable[[], None] = unchecked) -> Path:
    if not 1 <= seconds <= 600 or not 0 < threshold <= 1:
        raise SoundError("Длина окна 1–600 с, порог больше 0 и не выше 1.")
    windows = load_window(manifest, settings.tracks, start, seconds, include_game=True)
    if not any(len(audio) for _, audio in windows.values()):
        raise SoundError("Окно за пределами записи.")
    events = []
    coverage = {}
    with managed(checkpoint, _yamnet, settings.runtime.yamnet_threads) as compute:
        names = compute(None)
        for role, (origin, audio) in windows.items():
            coverage[role] = {"origin_seconds": str(origin), "samples": len(audio)}
            if len(audio):
                events.extend(candidates(
                    _batches(compute, audio), names, role, getattr(settings.tracks, role),
                    origin, len(audio), threshold, settings.laughter,
                ))
    events.sort(key=lambda event: event["start"])
    data = {
        "model": "YAMNet", "model_sha256": MODEL, "threshold": threshold,
        "laughter": asdict(settings.laughter),
        "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
        "start": start, "seconds": seconds, "sample_rate": RATE,
        "coverage": coverage, "events": events,
    }
    root = Path("workspace")
    root.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=root, prefix="sounds-"))
    (folder / "events.json").write_text(
        json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8"
    )
    write_review(folder, events, windows, laughter=True)
    return write_review(folder, events, windows)


def main() -> int:
    parser = argparse.ArgumentParser(description="Кандидаты звуковых событий YAMNet")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--threshold", type=float, default=0.2, help="Порог звуков кроме смеха")
    args = parser.parse_args()
    level = "INFO"
    event = Event.SOUNDS_FAILED
    try:
        settings = load_settings(args.config)
        level = settings.log_level
        with monitor(settings.runtime.profile, settings.runtime.gpu_index) as check:
            print(run(args.manifest, settings, args.start, args.seconds, args.threshold, check))
        event = Event.SOUNDS_READY
    except (ConfigError, SpeechInputError, SoundError, ResourceError) as exc:
        print(exc, file=sys.stderr)
    except (ImportError, OSError, RuntimeError):
        print("Проверьте ONNX Runtime и доступ к локальным файлам.", file=sys.stderr)
    try:
        write_event(event, level)
    except OSError:
        print("Не удалось записать журнал.", file=sys.stderr)
        return 2
    return int(event is Event.SOUNDS_FAILED)


if __name__ == "__main__":
    raise SystemExit(main())
