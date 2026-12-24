"""Offline classification with entire recordings held out, including other selections."""
from collections import Counter
from dataclasses import dataclass
from math import log

LABELS = ("game", "speech", "both")


@dataclass(frozen=True)
class Case:
    key: str
    recording: str
    features: tuple[bool, ...]


def compare(cases: list[Case], labels: dict[str, str]) -> dict[str, dict]:
    """Bernoulli naive Bayes with Laplace smoothing and a training-only prior."""
    if not cases or not cases[0].features:
        raise ValueError("Empty sample")
    keys = {row.key for row in cases}
    if (len(keys) != len(cases) or set(labels) != keys
            or set(labels.values()) - {*LABELS, "unknown"}):
        raise ValueError("Invalid labels or duplicate keys")
    for row in cases:
        if (not row.recording.strip() or not row.key.strip()
                or len(row.features) != len(cases[0].features)
                or any(type(x) is not bool for x in row.features)):
            raise ValueError("Invalid example")
    result = {}
    for held in sorted({row.recording for row in cases}):
        train = [r for r in cases if r.recording != held and labels[r.key] in LABELS]
        counts = Counter(labels[r.key] for r in train)
        if set(counts) != set(LABELS):
            raise ValueError("Missing training category")
        positives = {c: [sum(col) for col in zip(*(r.features for r in train
                                                  if labels[r.key] == c))]
                     for c in LABELS}
        for row in cases:
            if row.recording != held:
                continue
            scores = {}
            for c in LABELS:
                n = counts[c]
                scores[c] = log(n + 1) + sum(
                    log(((p if value else n - p) + 1) / (n + 2))
                    for p, value in zip(positives[c], row.features, strict=True))
            result[row.key] = dict(prediction=max(scores, key=scores.get),
                                   majority=max(LABELS, key=counts.get),
                                   train_size=len(train))
    return result
