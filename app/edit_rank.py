"""Offline rank fusion. Fit editorial cues only on a different recording."""
from math import isfinite

import numpy as np


def similarity(train: list[dict], test: list[dict], key: str) -> list[float]:
    """Nearest positive examples, standardized on the training recording."""
    if not train or not test or {r["source"] for r in train} & {r["source"] for r in test}:
        raise ValueError("Distinct nonempty recordings required")
    x = np.asarray([r["signals"] for r in train], dtype=float)
    y = np.asarray([r["signals"] for r in test], dtype=float)
    if (x.ndim != 2 or y.ndim != 2 or x.shape[1] != y.shape[1] or not x.shape[1]
            or not np.isfinite(x).all() or not np.isfinite(y).all()):
        raise ValueError("Invalid signals")
    examples = x[[bool(r[key]) for r in train]]
    if not len(examples):
        raise ValueError("No positive references")
    scale = x.std(axis=0)
    scale[scale < 1e-6] = 1
    return [-float(np.sort(np.mean(((examples - v) / scale) ** 2, axis=1))[:3].mean())
            for v in y]


def order(train: list[dict], test: list[dict], *, editorial: bool = True) -> list[int]:
    """Input order is baseline rank. Equal votes for baseline, ratings and editorial cues."""
    if not test:
        raise ValueError("Empty test recording")
    indices = range(len(test))
    total = [2*i for i in indices]
    axes = [[r[k] for r in test] for k in ("humor", "edit")]
    if editorial:
        axes.extend(similarity(train, test, k) for k in ("final", "color"))
    for scores in axes:
        if not all(map(isfinite, scores)):
            raise ValueError("Invalid scores")
        ranking = sorted(indices, key=lambda i: -scores[i])
        # Midranks prevent a constant model from voting for baseline twice.
        start = 0
        while start < len(ranking):
            end = start + 1
            while end < len(ranking) and scores[ranking[end]] == scores[ranking[start]]:
                end += 1
            for i in ranking[start:end]:
                total[i] += (start + end - 1) / 2
            start = end
    return sorted(indices, key=lambda i: total[i])
