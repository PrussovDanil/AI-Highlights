"""Compare llama.cpp completion timings for the same ordered requests."""
from collections.abc import Sequence
from dataclasses import dataclass
from math import isfinite
from statistics import median


@dataclass(frozen=True)
class BenchStats:
    tokens: int
    tokens_per_second: float
    median_seconds: float
    active_seconds: float


def summarize(calls: Sequence[dict]) -> BenchStats:
    if not calls:
        raise ValueError("Missing measurements")
    for row in calls:
        if type(row.get("predicted_n")) is not int or row["predicted_n"] <= 0:
            raise ValueError("Invalid generated token count")
        for field in ("predicted_ms", "elapsed"):
            value = row.get(field)
            if type(value) not in (float, int) or not isfinite(value) or value <= 0:
                raise ValueError("Invalid timing")
    tokens = sum(row["predicted_n"] for row in calls)
    seconds = sum(row["predicted_ms"] for row in calls) / 1000
    durations = [row["elapsed"] for row in calls]
    return BenchStats(tokens, tokens / seconds, median(durations), sum(durations))


def compare(left: Sequence[dict], right: Sequence[dict]) -> tuple[BenchStats, BenchStats]:
    if len(left) != len(right) or any(
        not a.get("digest") or a["digest"] != b.get("digest") for a, b in zip(left, right)
    ):
        raise ValueError("Mismatched requests")
    return summarize(left), summarize(right)
