"""Offline experiment on author-labelled dialogue clips. No ranking side effects."""
from collections import Counter, defaultdict
from math import dist, isfinite
from statistics import mean

LABELS = {"Tan": "dialogue", "Lime": "calm", "Brown": "dark"}
Vector = tuple[float, ...]


def intervals(timelines: list[dict], source: int, fps: float) -> list[tuple[float, float, str]]:
    """Collapse exact copies and adjacent edits of the same class on the source clock."""
    if not isfinite(fps) or fps <= 0:
        raise ValueError("Invalid source frame rate")
    colors: dict[tuple[int, int], set[str]] = defaultdict(set)
    for timeline in timelines:
        for row in timeline["rows"]:
            if row["source"] != source or not row["enabled"]:
                continue
            a, b = sorted((row["a"], row["b"]))
            if a < 0 or not all(type(t) is int for t in (a, b)):
                raise ValueError("Invalid source frames")
            if a != b and row["color"]:
                colors[a, b].add(row["color"])
    spans = []
    for (a, b), tags in sorted(colors.items()):
        if len(tags) != 1 or not tags <= LABELS.keys():
            continue
        label = LABELS[next(iter(tags))]
        if spans and spans[-1][2] == label and a <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(b, spans[-1][1]), label)
        else:
            spans.append((a, b, label))
    return [(a / fps, b / fps, label) for a, b, label in spans]


def features(a: float, b: float, speech: list[dict], events: list[dict]) -> Vector | None:
    """Bounded features. Do not infer a category from silence."""
    if not 0 <= a < b or not isfinite(b):
        raise ValueError("Invalid interval")
    lines = sorted((x for x in speech if not x.get("review") and
                    a <= (x["start"] + x["end"]) / 2 < b), key=lambda x: x["start"])
    if not lines:
        return None
    laughs = [x for x in events if x["category"] == "laughter" and a <= x["peak"] < b]
    changes = sum(x["role"] != y["role"] for x, y in zip(lines, lines[1:]))
    return (
        changes / max(1, len(lines) - 1),
        min(1., sum(len(x["text"].split()) for x in lines) / (4 * (b - a))),
        sum("?" in x["text"] for x in lines) / len(lines),
        sum("!" in x["text"] for x in lines) / len(lines),
        max((x["score"] for x in laughs), default=0.),
        min(1., len(laughs) * 4 / (b - a)),
    )


def train(samples: list[tuple[str, Vector]]) -> dict[str, Vector]:
    groups: dict[str, list[Vector]] = defaultdict(list)
    for label, vector in samples:
        if label not in LABELS.values() or len(vector) != 6 or not all(map(isfinite, vector)):
            raise ValueError("Invalid labelled sample")
        groups[label].append(vector)
    if set(groups) != set(LABELS.values()):
        raise ValueError("Missing training class")
    return {key: tuple(map(mean, zip(*rows))) for key, rows in groups.items()}


def evaluate(model: dict[str, Vector], samples: list[tuple[str, Vector]]) -> dict:
    counts = Counter(label for label, _ in samples)
    if not counts or set(counts) != set(model):
        raise ValueError("Missing evaluation class")
    hits = Counter(label for label, vector in samples
                   if min(sorted(model), key=lambda key: dist(model[key], vector)) == label)
    return dict(counts=dict(counts), hits=dict(hits), correct=sum(hits.values()),
                baseline=counts["dialogue"], balanced=mean(hits[k]/n for k, n in counts.items()))


def combine(model: dict[str, Vector], vector: Vector | None, category: str) -> str:
    """Experiment only. Voice cues alone cannot justify a sensitive label."""
    if category not in {*LABELS.values(), "unknown"}:
        raise ValueError("Invalid text category")
    if category != "dialogue" or vector is None:
        return category
    if (set(model) != set(LABELS.values()) or
            any(len(v) != 6 or not all(map(isfinite, v)) for v in [vector, *model.values()])):
        raise ValueError("Invalid scene features")
    distances = {name: dist(center, vector) for name, center in model.items()}
    if distances["calm"] < min(distances["dark"], distances["dialogue"]):
        return "calm"
    return category
