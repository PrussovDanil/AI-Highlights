"""Audio evidence for ranking scenes, independent of manual review labels."""
from collections.abc import Iterable
from dataclasses import dataclass
from math import isfinite

from app.edit_classifier import predict_edits


@dataclass(frozen=True)
class VoiceEvidence:
    microphone: float
    discord: float
    seconds: float
    bouts: int
    reaction: float

    @property
    def peak(self) -> float:
        return max(self.microphone, self.discord)

    def features(self) -> list[float]:
        return [self.peak, self.microphone, self.discord, self.seconds,
                float(self.bouts)]


def evidence(events: Iterable[dict], start: float, end: float) -> VoiceEvidence:
    """Measure overlapping voice events. Count concurrent laughter only once."""
    if not 0 <= start < end or not isfinite(end):
        raise ValueError("Invalid interval")
    peaks = {"microphone": 0.0, "discord": 0.0}
    spans = []
    reaction = 0.0
    for event in events:
        role, kind = event["role"], event["category"]
        if role not in peaks or kind not in ("laughter", "shout", "gasp", "groan"):
            continue
        a, b, score = event["start"], event["end"], event["score"]
        if not 0 <= a < b or not isfinite(b) or not 0 <= score <= 1:
            raise ValueError("Invalid voice event")
        if b <= start or a >= end:
            continue
        if kind == "laughter":
            spans.append((max(a, start), min(b, end)))
            peaks[role] = max(peaks[role], score)
        else:
            reaction = max(reaction, score)
    seconds, bouts, last = 0.0, 0, None
    for a, b in sorted(spans):
        if last is None or a > last:
            bouts += 1
            last = a
        seconds += max(0.0, b - last)
        last = max(last, b)
    return VoiceEvidence(peaks["microphone"], peaks["discord"], seconds, bouts, reaction)


def audio_order(scenes: list[dict], events: list[dict], training: list[list[float]],
                labels: list[bool], depth: int = 3) -> list[int]:
    """Promote leaders from each search, then rank by learned laughter evidence.

    The caller must exclude the entire target recording from training.
    All indices are returned, including scenes with no detected laughter.
    """
    if type(depth) is not int or depth < 0:
        raise ValueError("Invalid branch depth")
    rows = [evidence(events, s["start"], s["end"]) for s in scenes]
    predictions = predict_edits(training, labels, [r.features() for r in rows])
    leaders = set()
    for arm in ("laugh", "dialogue", "game", "baseline"):
        scores = [s["base"].get(arm) for s in scenes]
        if any(v is not None and not isfinite(v) for v in scores):
            raise ValueError("Invalid branch score")
        eligible = [i for i, v in enumerate(scores) if v is not None and v > 0]
        leaders.update(sorted(eligible, key=lambda i: (-scores[i], scenes[i]["start"]))[:depth])
    return sorted(range(len(rows)), key=lambda i: (
        i not in leaders, -predictions[i], -(scenes[i]["base"].get("baseline") or 0),
        scenes[i]["start"]))
