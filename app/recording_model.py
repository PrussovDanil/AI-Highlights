"""Cross-recording ranking using optional Resolve colour prototypes."""
from math import dist, isfinite

from app import color_study, preference_model

BASE = preference_model.NAMES[1:]  # Scene scores differ across selector versions.
STYLES = tuple(sorted(color_study.LABELS.values()))


def _vector(row: dict, centers: dict) -> list[float]:
    x = list(row["x"])
    if len(x) != len(BASE):
        raise ValueError("Unexpected audio features")
    if centers:
        v = row["voice"]
        if v is None:
            return x + [0.] * len(STYLES)
        if len(v) != 6 or not all(map(isfinite, v)):
            raise ValueError("Invalid dialogue features")
        x.extend(1 / (1 + dist(v, centers[k])) for k in STYLES)
    return x


def train(rows: list[dict], samples: list[tuple[int, str, tuple]], held_out: int) -> dict:
    """Exclude the entire recording from both supervision channels before fitting."""
    rated = [r for r in rows if r["source"] != held_out and r["rating"] is not None]
    examples = [(k, v) for source, k, v in samples if source != held_out]
    if any(len(v) != 6 or not all(map(isfinite, v)) for _, v in examples):
        raise ValueError("Invalid colour prototype sample")
    centers = color_study.train(examples) if examples else {}
    names = BASE + STYLES if centers else BASE
    model = preference_model.fit([_vector(r, centers) for r in rated],
                                 [r["rating"] for r in rated], names=names)
    return dict(centers=centers, model=model, held_out=held_out,
                rated=len(rated), examples=len(examples))


def evaluate(model: dict, rows: list[dict]) -> list[float]:
    if any(r["source"] != model["held_out"] for r in rows):
        raise ValueError("Expected only the held-out recording")
    centers = model["centers"]
    return preference_model.predict(model["model"], [_vector(r, centers) for r in rows],
                                    names=BASE + STYLES if centers else BASE)
