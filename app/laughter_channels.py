"""Compare sources of laughter without inferring speaker identity."""
from collections.abc import Iterable, Sequence
from math import isfinite

from app.voice_evidence import VoiceEvidence, evidence


def channel_features(events: Iterable[dict], start: float, end: float) -> dict[str, list[float]]:
    """Build comparable inputs from the same interval, with and without role labels."""
    local = []
    remote = []
    for event in events:
        if event["category"] != "laughter":
            continue
        if event["role"] == "microphone":
            local.append(event)
        elif event["role"] == "discord":
            remote.append(event)

    def compact(row: VoiceEvidence) -> list[float]:
        return [row.peak, row.seconds, float(row.bouts)]

    merged = evidence(local + remote, start, end)
    mic = compact(evidence(local, start, end))
    chat = compact(evidence(remote, start, end))
    return {
        "merged": compact(merged),
        "microphone": mic,
        "discord": chat,
        "current": merged.features(),
        "separate": mic + chat,
    }


def expected_hits(scores: Sequence[float], labels: Sequence[bool], limit: int) -> float:
    """Mean hits under a uniform tie break at the review cutoff for one recording."""
    if (len(scores) != len(labels) or type(limit) is not int or not 0 < limit <= len(scores)
            or not all(isfinite(s) for s in scores) or any(type(y) is not bool for y in labels)):
        raise ValueError("Invalid ranking inputs")
    cutoff = sorted(scores, reverse=True)[limit - 1]
    above = [y for s, y in zip(scores, labels, strict=True) if s > cutoff]
    tied = [y for s, y in zip(scores, labels, strict=True) if s == cutoff]
    return sum(above) + (limit - len(above)) * sum(tied) / len(tied)
