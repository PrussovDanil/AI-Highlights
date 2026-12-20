"""Local Russian speech recognition for short, independently timed OBS tracks."""

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from contextlib import contextmanager
from fractions import Fraction
from importlib.metadata import version
from pathlib import Path
from typing import Any, Callable

from app.audio import RATE
from app.events import Event, write_event
from app.gpu_check import configure_cuda
from app.inference import managed
from app.resources import ResourceError, monitor, unchecked
from app.settings import ConfigError, Settings, load_settings
from app.speech_input import SpeechInputError, load_window

VAD = dict(min_silence_duration_ms=550, speech_pad_ms=200, max_speech_duration_s=26)
DECODING = dict(
    language="ru", word_timestamps=True, beam_size=5, temperature=0.0,
    condition_on_previous_text=False, vad_filter=False, no_repeat_ngram_size=4,
    repetition_penalty=1.1,
)


GAME_TERMS = ("ульта", "ультанул", "ультануть", "ультимейт", "промахнулся",
              "тимкилл", "тиммейт", "хил", "хилить", "ганк", "кулдаун",
              "стан", "застанил", "бафф", "дебафф", "респаун", "катка", "фраг")


def vocabulary(path: Path | None = None, *, extra: tuple[str, ...] = ()) -> str:
    """Short decoder hints, never a find-and-replace on recognized words."""
    terms = list(GAME_TERMS)
    for term in extra:
        if term.casefold() not in {s.casefold() for s in terms}:
            terms.append(term)
    if path is not None:
        if path.stat().st_size > 8192:
            raise ValueError("Слишком большой словарь")
        for raw in path.read_text("utf-8-sig").splitlines():
            term = raw.strip()
            if not term or term.startswith("#"):
                continue
            if not re.fullmatch(r"[\w][\w .'-]{0,47}", term):
                raise ValueError("Проверьте термин в словаре")
            if term.casefold() not in {s.casefold() for s in terms}:
                terms.append(term)
    result = ", ".join(terms)
    if len(result) > 360:
        raise ValueError("Сократите словарь до 360 символов вместе с базовыми терминами")
    return result


DEFAULT_HINTS = vocabulary()


def decoding(hints: str | None) -> dict:
    return dict(DECODING, hotwords=hints) if hints else DECODING.copy()


def groups(intervals: list[dict]) -> list[tuple[int, int]]:
    """Keep short pauses intact. Decode each sample at most once per track."""
    spans: list[tuple[int, int]] = []
    for interval in intervals:
        left, right = interval["start"], interval["end"]
        if spans and left - spans[-1][1] <= 2 * RATE and right - spans[-1][0] <= 28 * RATE:
            spans[-1] = spans[-1][0], right
        else:
            spans.append((left, right))
    return spans


def detect(origin: Fraction, audio: Any) -> dict:
    from faster_whisper.vad import get_speech_timestamps

    intervals = get_speech_timestamps(audio, **VAD) if len(audio) else []
    return {
        "origin_seconds": str(origin), "samples": len(audio),
        "vad": [{"start": int(x["start"]), "end": int(x["end"])} for x in intervals],
        "status": "speech" if intervals else ("no_speech" if len(audio) else "missing"),
    }


def recognize(model: Any, role: str, audio: Any, plan: dict,
              checkpoint: Callable[[], None] = unchecked, *, hints: str | None = DEFAULT_HINTS) -> dict:
    return _recognize(lambda part: model.transcribe(part, **decoding(hints))[0],
                      role, audio, plan, checkpoint)


def _recognize(decode: Callable, role: str, audio: Any, plan: dict,
               checkpoint: Callable[[], None] = unchecked) -> dict:
    origin = Fraction(plan["origin_seconds"])
    segments, gaps = [], []
    for left, right in groups(plan["vad"]):
        # Restore original positions directly, without concatenating disjoint spans.
        def timestamp(seconds: float) -> float:
            pos = min(right, max(left, left + round(seconds * RATE)))
            return float(origin + Fraction(pos, RATE))

        checkpoint()
        decoded = decode(audio[left:right])
        for seg in decoded:
            if not seg.text.strip():
                continue
            words = [
                {"word": w.word, "start": timestamp(w.start), "end": timestamp(w.end),
                 "probability": w.probability}
                for w in seg.words or []
            ]
            start, end = timestamp(seg.start), timestamp(seg.end)
            flags = []
            if re.search(r"(.)\1{7,}|\b(\w+)(?:\W+\2\b){3,}", seg.text.casefold()):
                flags.append("repetition")
            if (
                not words or end <= start or len(words) > 8 * (end - start) + 2
                or any(w["end"] <= w["start"] for w in words)
            ):
                flags.append("timing")
            if seg.avg_logprob < -1 or seg.no_speech_prob > 0.6:
                flags.append("low_confidence")
            segments.append({
                "role": role, "start": start, "end": end, "review": flags,
                "text": seg.text.strip(), "avg_logprob": seg.avg_logprob,
                "no_speech_prob": seg.no_speech_prob, "words": words,
            })
    for interval in plan["vad"]:
        start = float(origin + Fraction(interval["start"], RATE))
        end = float(origin + Fraction(interval["end"], RATE))
        if not any(s["start"] < end and s["end"] > start for s in segments):
            gaps.append({"start": start, "end": end})
    return {**plan, "segments": segments, "unrecognized": gaps}


def write_json(path: Path, data: dict) -> None:
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(payload)


def readable(tracks: dict) -> str:
    def clock(value: float) -> str:
        minutes, ms = divmod(round(value * 1000), 60000)
        hours, minutes = divmod(minutes, 60)
        return f"{hours:02}:{minutes:02}:{ms // 1000:02}.{ms % 1000:03}"

    lines = []
    for role, track in tracks.items():
        label = "Микрофон" if role == "microphone" else "Discord"
        for segment in track["segments"] + track["unrecognized"]:
            start, end = segment["start"], segment["end"]
            text = segment.get("text", "[речь не распознана]")
            flag = "[проверить] " if segment.get("review") else ""
            lines.append((start, f"{clock(start)} – {clock(end)}  {label}  {flag}{text}"))
    return "\n".join(line for _, line in sorted(lines)) + "\n"


@contextmanager
def _vad():
    yield detect


@contextmanager
def _whisper(folder: Path, runtime: Any, hints: str | None = DEFAULT_HINTS):
    os.environ["HF_HUB_OFFLINE"] = "1"
    if runtime.device == "cuda":
        configure_cuda()
    from faster_whisper import WhisperModel

    model = WhisperModel(
        str(folder), device=runtime.device, device_index=runtime.gpu_index,
        compute_type=runtime.compute_type, cpu_threads=runtime.cpu_threads,
        num_workers=1, local_files_only=True,
    )

    def decode(part: Any) -> Any:
        if part is None:
            return model.model.device, model.model.compute_type
        return list(model.transcribe(part, **decoding(hints))[0])

    yield decode


def run(manifest: Path, start: int, seconds: int, settings: Settings, name: str,
        checkpoint: Callable[[], None] = unchecked, *, hints: str | None = DEFAULT_HINTS) -> Path:
    if not 1 <= seconds <= 600:
        raise SpeechInputError("Выберите от 1 до 600 секунд.")
    if hints == DEFAULT_HINTS and settings.game.terms:
        hints = vocabulary(extra=settings.game.terms)
    windows = load_window(manifest, settings.tracks, start, seconds)
    if not any(len(audio) for _, audio in windows.values()):
        raise SpeechInputError("Окно за пределами обеих дорожек.")
    runtime = settings.runtime
    folder = Path("models") / name
    if not all((folder / file).is_file() for file in ("model.bin", "tokenizer.json", "config.json")):
        raise SpeechInputError("Нет локальной модели. Проверьте каталог models.")
    root = Path("workspace")
    root.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="speech-", dir=root))
    plans = {}
    with managed(checkpoint, _vad) as vad:
        for role, window in windows.items():
            plans[role] = vad(*window)
    data = {
        "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
        "start": start, "seconds": seconds, "sample_rate": RATE, "vad_options": VAD,
        "tracks": plans,
    }
    write_json(out / "vad.json", data)
    with (folder / "model.bin").open("rb") as weights:
        digest = hashlib.file_digest(weights, "sha256").hexdigest()
    before = time.perf_counter()
    results = {}
    with managed(checkpoint, _whisper, folder, runtime, hints) as decode:
        device, compute_type = decode(None)
        loaded = time.perf_counter()
        for role, (_, audio) in windows.items():
            results[role] = _recognize(decode, role, audio, plans[role])
    data.update(
        tracks=results, model=name, model_sha256=digest, decoding=decoding(hints),
        game_profile=settings.game.name,
        faster_whisper=version("faster-whisper"), ctranslate2=version("ctranslate2"),
        device=device, compute_type=compute_type,
        load_seconds=loaded - before, inference_seconds=time.perf_counter() - loaded,
    )
    (out / "transcript.txt").write_text(readable(results), encoding="utf-8")
    target = out / "transcript.json"
    write_json(target, data)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="Локальное распознавание микрофона и Discord")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--model", choices=("tiny", "base", "small", "medium", "large-v3",
                                            "large-v3-turbo"))
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument("--game-slang", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--vocabulary", type=Path, help="Extra gaming terms, one per line")
    parser.add_argument("--game", help="Game profile for this recording")
    args = parser.parse_args()
    level = "INFO"
    event = Event.SPEECH_FAILED
    try:
        settings = load_settings(args.config, game=args.game)
        level = settings.log_level
        if not args.game_slang and args.vocabulary:
            parser.error("--vocabulary requires --game-slang")
        hints = vocabulary(args.vocabulary, extra=settings.game.terms) if args.game_slang else None
        with monitor(settings.runtime.profile, settings.runtime.gpu_index) as check:
            path = run(args.manifest, args.start, args.seconds, settings,
                       args.model or settings.runtime.model, check, hints=hints)
        print(path)
        event = Event.SPEECH_READY
    except (ConfigError, SpeechInputError, ResourceError) as exc:
        print(exc, file=sys.stderr)
    except (RuntimeError, ValueError, OSError, ImportError):
        print("Проверьте зависимости, модель, доступ к workspace и свободную память.", file=sys.stderr)
    try:
        write_event(event, level)
    except OSError:
        print("Не удалось записать журнал.", file=sys.stderr)
        return 2
    return int(event is Event.SPEECH_FAILED)


if __name__ == "__main__":
    raise SystemExit(main())
