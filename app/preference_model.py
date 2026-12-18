"""Small regularized classifier for an author's 6+ review preference."""
from math import isfinite
import numpy as np

from app.humor_profile import dialogue_turns
from app.laugh_context import trusted
from app.review_rank import signals
from app.scoring import VOICES

NAMES = ("scene_score", "seconds", "strong_peaks", "all_peaks", "laugh_tracks",
         "laugh_seconds", "turns", "words", "switches", "question", "other_laugh")


def features(scene: dict, lines: list[dict], events: list[dict], confident: float) -> list[float]:
    strong, peaks, _ = signals(scene, events, confident)
    turns = dialogue_turns(scene, lines)
    a, b = scene["start"], scene["end"]
    laughs = [e for e in events if e["role"] in VOICES and e["category"] == "laughter"
              and a <= e["peak"] < b and trusted(e, confident)]
    # Union duration avoids double counting overlapping detector windows.
    cursor, duration = a, 0.
    for e in sorted(laughs, key=lambda x: x["start"]):
        if not e["start"] <= e["peak"] <= e["end"]:
            raise ValueError("Invalid laughter interval")
        end = min(b, e["end"])
        duration += max(0, end - max(cursor, e["start"]))
        cursor = max(cursor, end)
    text = " ".join(t["text"] for t in turns)
    switches = sum(x["role"] != y["role"] for x, y in zip(turns, turns[1:]))
    cross = any(t["role"] != e["role"] and 0 <= e["peak"] - t["end"] <= 2
                for t in turns for e in laughs)
    return [scene["score"], b-a, strong, peaks, len({e["role"] for e in laughs}),
            duration, len(turns), len(text.split()), switches, int("?" in text), int(cross)]


def _matrix(rows: list[list[float]], names: tuple[str, ...]) -> np.ndarray:
    if not names or len(set(names)) != len(names):
        raise ValueError("Invalid feature names")
    x = np.asarray(rows, dtype=float)
    if x.shape != (len(rows), len(names)) or not len(x) or not np.isfinite(x).all():
        raise ValueError("Invalid feature matrix")
    return x


def fit(rows: list[list[float]], ratings: list[int], penalty: float = 10.,
        *, names: tuple[str, ...] = NAMES) -> dict:
    """L2 logistic regression with unpenalized intercept and training-only scaling."""
    x = _matrix(rows, names)
    if (len(ratings) != len(x) or not isfinite(penalty) or penalty <= 0 or
            any(type(r) is not int or not 1 <= r <= 10 for r in ratings)):
        raise ValueError("Invalid ratings or penalty")
    y = np.asarray(ratings) >= 6
    if y.all() or not y.any():
        raise ValueError("Both classes required")
    center, scale = x.mean(axis=0), x.std(axis=0)
    scale[scale < 1e-9] = 1
    z = np.column_stack((np.ones(len(x)), (x-center)/scale))
    reg = np.diag([0.] + [penalty]*len(names))
    w = np.zeros(z.shape[1])
    for _ in range(50):
        p = 1 / (1 + np.exp(-np.clip(z @ w, -40, 40)))
        h = z.T @ ((p*(1-p))[:, None]*z) + reg
        step = np.linalg.solve(h, z.T @ (p-y) + reg @ w)
        w -= step
        if np.max(np.abs(step)) < 1e-8:
            return dict(names=list(names), center=center.tolist(), scale=scale.tolist(),
                        weights=w.tolist(), penalty=penalty, threshold=6)
    raise ValueError("Classifier failed to converge")


def predict(model: dict, rows: list[list[float]], *, names: tuple[str, ...] = NAMES) -> list[float]:
    x = _matrix(rows, names)
    center, scale = _matrix([model["center"], model["scale"]], names)
    w = np.asarray(model["weights"], dtype=float)
    if (model["names"] != list(names) or model["threshold"] != 6 or (scale <= 0).any()
            or w.shape != (len(names)+1,) or not np.isfinite(w).all()):
        raise ValueError("Invalid preference model")
    logits = (x-center)/scale @ w[1:] + w[0]
    return (1 / (1 + np.exp(-np.clip(logits, -40, 40)))).tolist()


def cross_validate(scenes: list[dict], rows: list[list[float]], labels: dict[int, int],
                   duration: float) -> dict[int, float]:
    """Return only held-out scores, keyed by zero-based scene index."""
    from app.humor_profile import splits

    if len(scenes) != len(rows) or not labels:
        raise ValueError("Mismatched scenes or missing labels")
    scores = {}
    for _, test, training in splits(scenes, labels, duration):
        if not test or test[0] not in labels:
            continue
        model = fit([rows[i] for i in training], list(training.values()))
        scores.update(zip(test, predict(model, [rows[i] for i in test]), strict=True))
    return scores
