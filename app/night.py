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

from app import long_review, multipass, speech_facts as facts, verified
from app.inference import managed
from app.large_dialogue import WEIGHTS
from app.local_llm import SERVER, SHA256, local_model
from app.night_runtime import LARGE_REST_SECONDS, REST_SECONDS, Halt, Session, awake, exclusive
from app.night_runtime import review_pacing
from app.resources import ResourceError, ResourceLimit, SensorError, monitor
from app.review_report import render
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


def cached(path: Path, digest: str, *, review: bool = False) -> str | None:
    if not path.exists():
        return None
    row = json.loads(path.read_bytes())
    if row["digest"] != digest or row["state"] not in ("ok", "invalid"):
        raise Halt("checkpoint_mismatch")
    if row["state"] == "ok":
        if review:
            if not isinstance(row.get("answer"), dict) or not row["answer"]:
                raise Halt("checkpoint_incomplete")
        elif any(set(row[k]) != set(facts.FIELDS) for k in ("quotes", "refs")):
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


def verify_device() -> str:
    settings = load_settings(Path("config.yaml"))
    if settings.runtime.profile != "gentle" or settings.runtime.gpu_index != 0:
        raise Halt("profile")
    listing = subprocess.check_output([str(SERVER), "--list-devices"], stderr=subprocess.STDOUT,
                                      timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
    devices = re.findall(rb"\bVulkan(\d+): NVIDIA GeForce RTX 4060 Laptop GPU(?=\s|$)", listing)
    if len(devices) != 1:
        raise Halt("device")
    return devices[0].decode("ascii")


@contextmanager
def night_worker(size: str, detailed: bool) -> Iterator[Callable]:
    """Configure only the disposable worker, then verify the remapped GPU."""
    index = verify_device()
    if index != "0":
        os.environ["GGML_VK_VISIBLE_DEVICES"] = index
        if verify_device() != "0":
            raise Halt("device")
    if size == "8":
        os.environ.update(LLAMA_ARG_LOAD_MODE="none", LLAMA_ARG_CACHE_RAM="0",
                          LLAMA_ARG_UBATCH="128")
    with (long_review.model if detailed else model)(size) as chat:
        yield chat


def review_plan(scenes: dict, terms: dict, *, detailed: bool = False) -> list[tuple[str, str, str, str]]:
    jobs = []
    version = hashlib.sha256(Path(multipass.__file__).read_bytes()).hexdigest()
    if detailed:
        version += hashlib.sha256(Path(verified.__file__).read_bytes()
                                  + Path(long_review.__file__).read_bytes()).hexdigest()
    for size, key, split, base in plan(scenes, False):
        if not split:
            continue
        source = multipass.evidence(scenes[key], terms)
        for stage in (long_review.STAGES if detailed else multipass.STAGES):
            raw = json.dumps([version, base, stage, source])
            jobs.append((size, key, stage, hashlib.sha256(raw.encode()).hexdigest()))
    return jobs


def review_step(chat: Callable, folder: Path, size: str, key: str, stage: str,
                lines: list[dict], terms: dict, *, detailed: bool = False) -> dict:
    source = multipass.evidence(lines, terms)
    if detailed:
        dependency = {"audit": "roles", "unfiltered": "roles", "linked": "audit"}.get(stage)
        previous = {}
        if dependency:
            path = folder / f"{size}-{key}-{dependency}.json"
            previous = json.loads(path.read_bytes()).get("answer", {})
        return dict(answer=long_review.step(chat, stage, source, previous))
    roles = None
    if stage == "linked":
        previous = json.loads((folder / f"{size}-{key}-roles.json").read_bytes())
        roles = previous.get("answer")
    return dict(answer=multipass.step(chat, stage, source, roles))


def run(folder: Path, scenes: dict, minutes: int, smoke: bool, *,
        terms: dict | None = None, pilot: bool = False, detailed: bool = False,
        pace: str = "night") -> dict:
    session = Session(folder, minutes)
    summary = dict(state="starting", started=datetime.now().isoformat(timespec="seconds"),
                   total=0, ok=0, invalid=0, reused=0, minutes=minutes,
                   pace=pace if detailed else "standard")

    def report(state: str) -> None:
        summary.update(state=state, updated=datetime.now().isoformat(timespec="seconds"),
                       model=session.model or None, cpu_max=session.peak_cpu or None,
                       gpu_max=session.peak_gpu or None,
                       pauses=session.pauses, ram_min_mib=session.min_ram,
                       memory_waits=session.memory_waits)
        atomic(folder / "report.json", summary)

    try:
        jobs = plan(scenes, smoke) if terms is None else review_plan(scenes, terms, detailed=detailed)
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
            suffix = int(split) if isinstance(split, bool) else split
            path = folder / f"{size}-{key}-{suffix}.json"
            status = cached(path, digest, review=terms is not None)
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
                    rest = LARGE_REST_SECONDS if size == "8" else REST_SECONDS
                    adaptive = False
                    if detailed:
                        rest, adaptive = review_pacing(size, pace)
                    while batch:
                        try:
                            report("running")
                            with monitor("gentle", 0, before_model=True, observe=session.watch_model) as guard:
                                with managed(guard, night_worker, size, detailed) as chat:
                                    while batch:
                                        key, split, path, digest = batch[0]
                                        session.wait(guard, 2 if pilot else rest, adaptive=adaptive)
                                        try:
                                            if terms is None:
                                                result = facts.extract(chat, scenes[key], split=split)
                                            else:
                                                result = review_step(chat, folder, size, key, split,
                                                                     scenes[key], terms, detailed=detailed)
                                            state = "ok"
                                        except ValueError as exc:
                                            if str(exc) != "Invalid stage output":
                                                raise
                                            state, result = "invalid", {}
                                        atomic(path, dict(digest=digest, state=state, **result))
                                        batch.pop(0)
                                        summary[state] += 1
                                        report("running")
                                        print(f'{summary["ok"] + summary["invalid"]}/{len(jobs)}', flush=True)
                        except ResourceLimit as exc:
                            if exc.code != "low_ram":
                                raise
                            session.observe(exc.reading, exc.code)
                            session.memory_waits += 1
                            report("waiting_ram")
                            session.wait_memory()
        if terms is not None:
            output = folder / "review.html"
            temp = output.with_suffix(".tmp")
            temp.write_text(render(folder, scenes, terms, detailed=detailed), encoding="utf8")
            temp.replace(output)
        report("complete_with_invalid" if summary["invalid"] else "complete")
    except Halt as exc:
        report(str(exc))
    except ResourceLimit as exc:
        report(exc.code)
    except SensorError as exc:
        report(exc.source.value[1])
    except ResourceError as exc:
        safe = {"Нет свежих показаний датчиков.": "stale_sample",
                "Некорректные показания датчиков.": "invalid_sample",
                "Сбой мониторинга.": "monitor_failure",
                "Не удалось проверить память или диск.": "memory_disk_sensor",
                "Не удалось завершить вычислительный процесс.": "worker_shutdown"}
        report(session.reason or safe.get(str(exc), "resource_stop"))
    except KeyboardInterrupt:
        report("manual_stop")
    except Exception as exc:
        report("failed_" + type(exc).__name__)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("smoke", "run", "stop", "status", "resume",
                                          "pilot", "resume-pilot", "prepare-review",
                                          "review", "resume-review"))
    parser.add_argument("--minutes", type=int, default=360)
    parser.add_argument("--detailed", action="store_true")
    parser.add_argument("--pace", choices=("day", "night"))
    args = parser.parse_args()
    if args.pace and (not args.detailed or args.action not in ("review", "resume-review")):
        parser.error("--pace requires review or resume-review with --detailed")
    if args.detailed and args.action not in ("prepare-review", "review", "resume-review"):
        parser.error("--detailed requires a review action")
    if not 1 <= args.minutes <= 720:
        parser.error("Expected 1 to 720 minutes")
    if ROOT.resolve().drive.upper() != "C:":
        parser.error("Local C drive required")
    ROOT.mkdir(exist_ok=True)
    if args.action == "stop":
        for name in ("smoke", "batch", "pilot", "review", "detailed"):
            folder = ROOT / name
            if folder.exists():
                (folder / "STOP").touch()
        return 0
    if args.action == "status":
        for path in ROOT.glob("*/report.json"):
            print(path.parent.name, path.read_text(encoding="utf8"))
        return 0
    smoke = args.action == "smoke"
    pilot = args.action in ("pilot", "resume-pilot")
    review = args.action in ("review", "resume-review", "prepare-review")
    folder = ROOT / ("pilot" if pilot else "review" if review else "smoke" if smoke else "batch")
    if args.detailed:
        folder = ROOT / "detailed"
    folder.mkdir(exist_ok=True)
    try:
        with exclusive(ROOT):
            if args.action in ("resume", "resume-review", "resume-pilot") or smoke:
                (folder / "STOP").unlink(missing_ok=True)
            scenes = json.loads((ROOT / "scenes.json").read_bytes())
            terms = None
            if review or pilot:
                config = json.loads((ROOT / "terms.json").read_bytes())
                terms = multipass.glossary(config["game"], config["personal"])
                if pilot:
                    scenes = {key: scenes[key] for key in config["pilot"]}
                    if not 1 <= len(scenes) <= 20:
                        raise ValueError("Invalid pilot")
            if review:
                jobs = review_plan(scenes, terms, detailed=args.detailed)
                queue = folder / "queue.json"
                if args.action == "prepare-review":
                    atomic(queue, dict(jobs=jobs))
                    print(json.dumps(dict(state="prepared", total=len(jobs))))
                    return 0
                if queue.exists() and json.loads(queue.read_bytes())["jobs"] != list(map(list, jobs)):
                    raise Halt("queue_mismatch")
            result = run(folder, scenes, args.minutes, smoke, terms=terms, pilot=pilot,
                         detailed=args.detailed, pace=args.pace or "night")
            print(json.dumps(result))
            return 0 if result["state"].startswith("complete") else 1
    except Halt as exc:
        print(json.dumps(dict(state=str(exc))))
    except (OSError, ValueError, KeyError) as exc:
        print(json.dumps(dict(state="input_or_storage_error", error=type(exc).__name__)))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
