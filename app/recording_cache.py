"""Versioned, content-checked local checkpoints for one recording."""
import hashlib
import json
import math
import os
import tempfile
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path


def signature(value: object) -> str:
    data = json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def atomic_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w",
                                     encoding="utf8", suffix=".tmp") as f:
        temp = Path(f.name)
        try:
            json.dump(value, f, ensure_ascii=False, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


class Checkpoints:
    def __init__(self, root: Path, settings: dict):
        self.root = root / signature(settings)

    def file(self, name: str) -> Path:
        if not name or not name.replace("-", "").isalnum():
            raise ValueError("Invalid checkpoint name")
        return self.root / (name + ".json")

    def get(self, name: str, validate: Callable[[dict], None]) -> dict | None:
        try:
            record = json.loads(self.file(name).read_bytes())
            value = record["data"]
            if record["check"] != signature([self.root.name, name, value]):
                return None
            validate(value)
            return value
        except (FileNotFoundError, ValueError, KeyError, TypeError, OverflowError, ZeroDivisionError):
            return None

    def put(self, name: str, value: dict, validate: Callable[[dict], None]) -> None:
        validate(value)
        atomic_json(self.file(name), dict(data=value, check=signature([self.root.name, name, value])))


def validate_block(data: dict, kind: str, start: int, end: float, role: str, track: int) -> None:
    if not isinstance(data, dict) or not 0 <= start < end:
        raise ValueError("Invalid block")
    ticks = (end - start) * 10
    if kind in ("motion", "events"):
        values = data["m" if kind == "motion" else "db"]
        if not isinstance(values, list) or not all(math.isfinite(v) for v in values):
            raise ValueError("Invalid samples")
        if kind == "motion":
            if len(values) + 1 not in (math.floor(ticks), math.ceil(ticks)):
                raise ValueError("Incomplete motion block")
            return
        if not isinstance(data["events"], list):
            raise ValueError("Invalid events")
        if len(values) != (math.floor(ticks + 1e-6) if role == "game" else 0):
            raise ValueError("Incomplete sound block")
        for event in data["events"]:
            if (event["role"] != role or event["obs"] != track or not event["category"]
                    or not 0 <= event["score"] <= 1
                    or not start <= event["start"] <= event["peak"] < event["end"] <= end + .001):
                raise ValueError("Invalid event")
        return
    if kind not in ("vad", "asr") or Fraction(data["origin_seconds"]) != start:
        raise ValueError("Invalid origin")
    if (type(data["samples"]) is not int or not isinstance(data["vad"], list)
            or abs(data["samples"] - ticks * 1600) > 1600):
        raise ValueError("Invalid speech length")
    last = 0
    for v in data["vad"]:
        if not last <= v["start"] < v["end"] <= data["samples"]:
            raise ValueError("Invalid speech spans")
        last = v["end"]
    if kind == "asr":
        if not isinstance(data["segments"], list) or not isinstance(data["unrecognized"], list):
            raise ValueError("Invalid transcript")
        for line in data["segments"]:
            if (line["role"] != role or not isinstance(line["text"], str)
                    or not isinstance(line["review"], list)
                    or not start <= line["start"] <= line["end"] <= end + .1):
                raise ValueError("Invalid speech location")


def join_motion(blocks: list[tuple[int, float, dict]], duration: float) -> list[float]:
    values: list[float] = []
    cursor = 0.0
    for start, end, block in blocks:
        if start != cursor or len(values) != start * 10:
            raise ValueError("Missing or misaligned motion block")
        validate_block(block, "motion", start, end, "", 0)
        values.extend([0.0, *block["m"]])
        cursor = end
    if cursor != duration:
        raise ValueError("Missing final motion block")
    return values
