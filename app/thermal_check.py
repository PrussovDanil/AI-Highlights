"""Repeat an approved selection on fresh speech with gentle monitoring."""

import argparse
import hashlib
import json
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import TextIO

from app import dialogue, sounds, speech
from app.resources import ResourceError, Sample, emergency, monitor
from app.settings import load_settings
from app.thermal_report import render


def windows(report: dict, digest: str) -> list[dict]:
    start, seconds = report["start"], report["end"] - report["start"]
    if (digest != report["manifest_sha256"] or type(start) is not int or start < 0
            or not 1 <= seconds <= 600 or not float(seconds).is_integer()):
        raise ValueError("Invalid source window")
    result = []
    cursor = start
    for group in report["shortlist"]:
        a, b = group["start"], group["end"]
        if not cursor <= a < b <= start + seconds or b-a > 120.001:
            raise ValueError("Invalid selection")
        result.append(dict(start=a, end=b))
        cursor = a
    if not result:
        raise ValueError("Empty selection")
    return result


@contextmanager
def measurement_log(path: Path) -> Iterator[TextIO]:
    stream = path.open("x", encoding="utf8")
    try:
        with stream:
            yield stream
    except (Exception, KeyboardInterrupt):
        try:
            if path.stat().st_size:
                print(render(path, interrupted=True), flush=True)
        except Exception:
            # Preserve the original shutdown reason even if reporting fails.
            print("Не удалось построить график по неполному журналу.", flush=True)
        raise
    print(render(path), flush=True)


def run(manifest: Path, selection: Path, config: Path, device: str) -> Path:
    settings = load_settings(config)
    runtime = settings.runtime
    if runtime.profile != "gentle" or runtime.device != "cuda":
        raise ResourceError("Проверка требует gentle и CUDA.")
    digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
    raw = selection.read_bytes()
    report = json.loads(raw)
    blocks = windows(report, digest)
    start, seconds = report["start"], int(report["end"] - report["start"])
    root = Path("workspace")
    root.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="thermal-", dir=root))
    print(out, flush=True)
    clock = time.monotonic()
    with measurement_log(out / "samples.jsonl") as log:
        def record(reading: Sample, mode: str) -> None:
            row = dict(asdict(reading), t=round(time.monotonic()-clock, 3), stage=stage,
                       state=mode, emergency=emergency(reading))
            print(json.dumps(row), file=log, flush=True)

        for stage in ("Whisper", "YAMNet", "Qwen"):
            print(stage, flush=True)
            with monitor("gentle", runtime.gpu_index, before_model=True, observe=record) as check:
                if stage == "Whisper":
                    transcript = speech.run(manifest, start, seconds, settings, "large-v3-turbo", check)
                    print(transcript, flush=True)
                elif stage == "YAMNet":
                    events = sounds.run(manifest, settings, start, seconds, 0.2, check)
                    print(events, flush=True)
                else:
                    data = dict(manifest_sha256=digest, shortlist=blocks,
                                source_selection_sha256=hashlib.sha256(raw).hexdigest(),
                                transcript_sha256=hashlib.sha256(transcript.read_bytes()).hexdigest())
                    path = out / "intervals.json"
                    path.write_text(json.dumps(data), encoding="utf8")
                    answers = dialogue.run(path, transcript, runtime.cpu_threads, device, check)
                    print(answers, flush=True)
            print(f"{stage} done {time.monotonic()-clock:.2f}", flush=True)
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("selection", type=Path)
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument("--device", default="Vulkan0")
    args = parser.parse_args()
    try:
        run(args.manifest, args.selection, args.config, args.device)
    except ResourceError as exc:
        print(exc)
        return 1
    except (ValueError, RuntimeError, OSError, LookupError, TypeError, ImportError):
        print("Проверьте исходное окно, локальные модели и зависимости.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
