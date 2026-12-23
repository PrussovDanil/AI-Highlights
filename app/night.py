"""Resumable offline Qwen speech experiment. No scheduler or cloud client."""
import argparse
import hashlib
import json
import os
import re
import subprocess
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterator

from app import speech_facts as facts
from app.inference import managed
from app.large_dialogue import WEIGHTS
from app.local_llm import SERVER, SHA256, local_model
from app.night_runtime import REST_SECONDS, Halt, Session, awake, exclusive
from app.resources import ResourceError, monitor
from app.settings import load_settings

ROOT = Path("workspace/night")
SIZES = ("4", "8")


def atomic(path: Path, value: dict) -> None:
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf8") as stream:
        json.dump(value, stream, ensure_ascii=False, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)


def plan(scenes: dict, smoke: bool) -> list[tuple[str, str, bool, str]]:
    if not isinstance(scenes, dict) or not 1 <= len(scenes) <= 500:
        raise ValueError("Invalid scene count")
    jobs = []
    for size in SIZES:
        for key in list(scenes)[:1] if smoke else scenes:
            lines = scenes[key]
            if not re.fullmatch(r"[a-z0-9-]{1,32}", key):
                raise ValueError("Invalid scene ID")
            for split in ((True,) if smoke else (True, False)):
                rows = facts.dialogue(lines, split)
                model = SHA256 if size == "4" else WEIGHTS[1]
                raw = json.dumps([1, model, facts.PROMPT, rows, split], allow_nan=False)
                jobs.append((size, key, split, hashlib.sha256(raw.encode()).hexdigest()))
    return jobs


def cached(path: Path, digest: str) -> str | None:
    if not path.exists():
        return None
    row = json.loads(path.read_bytes())
    if row["digest"] != digest or row["state"] not in ("ok", "invalid"):
        raise Halt("checkpoint_mismatch")
    if row["state"] == "ok" and any(set(row[k]) != set(facts.FIELDS) for k in ("quotes", "refs")):
        raise Halt("checkpoint_incomplete")
    return row["state"]


def archive(folder: Path) -> None:
    previous = folder / "report.json"
    if previous.exists():
        row = json.loads(previous.read_bytes())
        if row["state"] == "running":
            row["state"] = "interrupted"
        history = folder / "history"
        history.mkdir(exist_ok=True)
        atomic(history / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".json"), row)


@contextmanager
def model(size: str) -> Iterator[Callable]:
    with local_model(1, "Vulkan0", weights=WEIGHTS if size == "8" else None) as api:
        yield api.chat


def verify_device() -> None:
    settings = load_settings(Path("config.yaml"))
    if settings.runtime.profile != "gentle" or settings.runtime.gpu_index != 0:
        raise Halt("profile")
    listing = subprocess.check_output([str(SERVER), "--list-devices"], stderr=subprocess.STDOUT,
                                      timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
    if b"Vulkan0: NVIDIA GeForce RTX 4060 Laptop GPU" not in listing:
        raise Halt("device")


def run(folder: Path, scenes: dict, minutes: int, smoke: bool) -> dict:
    session = Session(folder, minutes)
    summary = dict(state="starting", started=datetime.now().isoformat(timespec="seconds"),
                   total=0, ok=0, invalid=0, reused=0, minutes=minutes)

    def report(state: str) -> None:
        summary.update(state=state, updated=datetime.now().isoformat(timespec="seconds"),
                       model=session.model or None, cpu_max=session.peak_cpu or None,
                       gpu_max=session.peak_gpu or None,
                       pauses=session.pauses)
        atomic(folder / "report.json", summary)

    try:
        jobs = plan(scenes, smoke)
        archive(folder)
        summary["total"] = len(jobs)
        manifest = folder / "plan.json"
        fingerprint = hashlib.sha256(json.dumps(jobs).encode()).hexdigest()
        if manifest.exists() and json.loads(manifest.read_bytes())["digest"] != fingerprint:
            raise Halt("checkpoint_mismatch")
        if not manifest.exists():
            atomic(manifest, dict(digest=fingerprint))
        pending = {size: [] for size in SIZES}
        for size, key, split, digest in jobs:
            path = folder / f"{size}-{key}-{int(split)}.json"
            status = cached(path, digest)
            if status:
                summary[status] += 1
                summary["reused"] += 1
            else:
                pending[size].append((key, split, path, digest))
        if any(pending.values()):
            session.check()
            verify_device()
            with awake():
                for size, batch in pending.items():
                    if not batch:
                        continue
                    session.model = size
                    report("running")
                    with monitor("gentle", 0, before_model=True, observe=session.observe) as guard:
                        with managed(guard, model, size) as chat:
                            for key, split, path, digest in batch:
                                session.wait(guard, REST_SECONDS)
                                try:
                                    result = facts.extract(chat, scenes[key], split=split)
                                    state = "ok"
                                except ValueError as exc:
                                    if str(exc) != "Invalid stage output":
                                        raise
                                    state, result = "invalid", {}
                                atomic(path, dict(digest=digest, state=state, **result))
                                summary[state] += 1
                                report("running")
                                print(f'{summary["ok"] + summary["invalid"]}/{len(jobs)}', flush=True)
        report("complete_with_invalid" if summary["invalid"] else "complete")
    except Halt as exc:
        report(str(exc))
    except ResourceError:
        report(session.reason or "resource_stop")
    except KeyboardInterrupt:
        report("manual_stop")
    except Exception as exc:
        report("failed_" + type(exc).__name__)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("smoke", "run", "stop", "status", "resume"))
    parser.add_argument("--minutes", type=int, default=360)
    args = parser.parse_args()
    if not 1 <= args.minutes <= 720:
        parser.error("Expected 1 to 720 minutes")
    if ROOT.resolve().drive.upper() != "C:":
        parser.error("Local C drive required")
    ROOT.mkdir(exist_ok=True)
    if args.action == "stop":
        for name in ("smoke", "batch"):
            folder = ROOT / name
            if folder.exists():
                (folder / "STOP").touch()
        return 0
    if args.action == "status":
        for path in ROOT.glob("*/report.json"):
            print(path.parent.name, path.read_text(encoding="utf8"))
        return 0
    smoke = args.action == "smoke"
    folder = ROOT / ("smoke" if smoke else "batch")
    folder.mkdir(exist_ok=True)
    try:
        with exclusive(ROOT):
            if args.action == "resume" or smoke:
                (folder / "STOP").unlink(missing_ok=True)
            scenes = json.loads((ROOT / "scenes.json").read_bytes())
            result = run(folder, scenes, args.minutes, smoke)
            print(json.dumps(result))
            return 0 if result["state"].startswith("complete") else 1
    except Halt as exc:
        print(json.dumps(dict(state=str(exc))))
    except (OSError, ValueError, KeyError) as exc:
        print(json.dumps(dict(state="input_or_storage_error", error=type(exc).__name__)))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
