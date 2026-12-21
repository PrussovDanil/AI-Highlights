"""Experimental, class-balanced humor classification on cached scene features."""
import re
from math import isfinite

import numpy as np

from app.editorial import CREDIT, FAIL, IRONY, PLAN, VOICES
from app.preference_model import NAMES

VERSION = "strength-v1"
SHIFT = re.compile(r"\b(?:вместо|вдруг|оказалось|зато|наоборот|а тут|в итоге|но я|а он)\b")


def tier(value: float) -> int:
    if not 1 <= value <= 10:
        raise ValueError("Invalid humor score")
    return int(value >= 3.5) + int(value >= 6.5)


def beats(row: dict) -> dict[str, float]:
    """Return times of possible setup, reversal and reaction around the peak."""
    a, peak, b = (row["scene"][k] for k in ("start", "peak", "end"))
    if not 0 <= a <= peak <= b or a == b or not isfinite(b):
        raise ValueError("Invalid scene")
    result = {}
    if row["x"][2] > 0:
        result["reaction"] = peak
    previous = []
    for s in sorted(row["turns"], key=lambda t: t["start"]):
        t, end = s["start"], s["end"]
        text = s["text"].strip().lower().replace("ё", "е")
        if (s["role"] not in VOICES or s.get("review") or not text or CREDIT.fullmatch(text)
                or not max(a, peak-16) <= t < end <= b or t > peak):
            continue
        for u, line in reversed(previous):
            gap = t-u["end"]
            if not 0 <= gap <= 6:
                continue
            cue = "?" in line or PLAN.search(line)
            reply = s["role"] != u["role"] and "?" in line and "?" not in text
            twist = FAIL.search(text) or SHIFT.search(text) or IRONY.search(text)
            if (cue or len(line.split()) >= 4) and (twist or reply):
                chain = dict(setup=u["start"], turn=t)
                if twist:
                    chain["contrast"] = t
                if reply:
                    chain["reply"] = t
                if "reaction" in result and 0 <= peak-end <= 4:
                    chain["payoff"] = peak
                if ("payoff" in chain, "contrast" in chain) >= ("payoff" in result, "contrast" in result):
                    result = {**({"reaction": peak} if "reaction" in result else {}), **chain}
                break
        previous.append((s, text))
    return result


def _matrix(rows: list[dict], story: bool) -> np.ndarray:
    data = []
    for r in rows:
        x = list(r["x"][:len(NAMES)]) + list(r["context_x"])
        if len(x) != len(NAMES)+5:
            raise ValueError("Invalid scene features")
        if story:
            times = beats(r)
            x.extend(int(k in times) for k in ("setup", "contrast", "reply", "payoff"))
        data.append(x)
    matrix = np.asarray(data, float)
    if not rows or matrix.ndim != 2 or not np.isfinite(matrix).all():
        raise ValueError("Invalid features")
    return matrix


def fit(rows: list[dict], *, story: bool = True) -> dict:
    x = _matrix(rows, story)
    if any(type(r["humor"]) is not int for r in rows):
        raise ValueError("Expected integer labels")
    y = np.array([tier(r["humor"]) for r in rows])
    counts = np.bincount(y, minlength=3)
    if not counts.all():
        raise ValueError("Need all three humor tiers")
    weights = len(rows)/(3*counts[y])
    mean = np.average(x, axis=0, weights=weights)
    scale = np.maximum(x.std(axis=0), 1e-6)
    z = np.clip((x-mean)/scale, -4, 4)
    design = np.column_stack((z, np.ones(len(x))))
    penalty = np.diag([30.]*len(mean)+[0.])
    left = design.T*weights
    coef = np.linalg.solve(left@design+penalty, left@np.eye(3)[y])
    return dict(version=VERSION, story=story, mean=mean.tolist(), scale=scale.tolist(),
                coef=coef.tolist(), counts=counts.tolist())


def predict(model: dict, rows: list[dict], *, margin: float = 0.) -> list[int]:
    if not 0 <= margin <= 1:
        raise ValueError("Invalid margin")
    if model["version"] != VERSION:
        raise ValueError("Unknown model")
    x = _matrix(rows, model["story"])
    z = np.clip((x-model["mean"])/model["scale"], -4, 4)
    scores = np.column_stack((z, np.ones(len(x)))) @ model["coef"]
    if scores.shape != (len(rows), 3) or not np.isfinite(scores).all():
        raise ValueError("Invalid model")
    # Regularized least squares scores are not calibrated probabilities.
    winners = scores.argmax(axis=1)
    if margin:
        ordered = np.sort(scores, axis=1)
        winners[ordered[:, 2]-ordered[:, 1] < margin] = 1
    return winners.tolist()


def validate(rows: list[dict], checkpoint, *, story: bool = True, margin: float = 0.) -> list[int]:
    groups = sorted({r["recording"] for r in rows})
    if len(groups) < 2:
        raise ValueError("Need independent recordings")
    result = [-1]*len(rows)
    for group in groups:
        checkpoint()
        indices = [i for i, r in enumerate(rows) if r["recording"] == group]
        model = fit([r for r in rows if r["recording"] != group], story=story)
        labels = predict(model, [rows[i] for i in indices], margin=margin)
        for i, y in zip(indices, labels, strict=True):
            result[i] = y
    return result
