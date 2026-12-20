"""Separate humour and edit regressions with a learned multi-label similarity."""
import re
from collections import Counter
from math import isfinite

import numpy as np

from app.humor_feedback import TYPES
from app.editorial import editorial_features
from app.preference_model import NAMES

VERSION = "dual-v1"
TARGETS = ("humor", "edit")
CATEGORIES = tuple(TYPES)
BINS = 128


def vector(audio: list[float], turns: list[str]) -> list[float]:
    """Stable hashed word stems. Keep raw dialogue out of saved weights."""
    from hashlib import blake2s

    if len(audio) != len(NAMES) or not all(map(isfinite, audio)):
        raise ValueError("Invalid scene features")
    words = re.findall(r"\w{4,}", " ".join(turns).casefold())
    counts = Counter(int.from_bytes(blake2s(w[:5].encode(), digest_size=4).digest(),
                                    "little") % BINS for w in words)
    text = np.array([counts[i] for i in range(BINS)], dtype=float)
    return list(audio) + (text / max(1., np.linalg.norm(text))).tolist()


EDITORIAL = "dual-editorial-v1"


def _matrix(rows: list[dict], context: bool = False, editorial: bool = False) -> np.ndarray:
    x = np.asarray([r["x"] for r in rows], dtype=float)
    if not rows or x.shape != (len(rows), len(NAMES)+BINS) or not np.isfinite(x).all():
        raise ValueError("Invalid input matrix")
    if context or editorial:
        extra = np.asarray([r.get("context_x", []) for r in rows], dtype=float)
        if extra.shape != (len(rows), 5) or not np.isfinite(extra).all():
            raise ValueError("Invalid context features")
        x = np.column_stack((x, extra))
    if editorial:
        if any("scene" not in r or "turns" not in r for r in rows):
            raise ValueError("Missing scene or dialogue")
        x = np.column_stack((x, [editorial_features(r["scene"], r["turns"]) for r in rows]))
    return x


def _design(x: np.ndarray, center: np.ndarray, scale: np.ndarray) -> np.ndarray:
    return np.clip((x-center)/scale, -4, 4)


def fit(rows: list[dict], *, context: bool = False, editorial: bool = False) -> dict:
    """Fit category axes only on explicitly tagged rows. Penalize rare tags."""
    x = _matrix(rows, context, editorial)
    if any(type(r[k]) is not int or not 1 <= r[k] <= 10 for r in rows for k in TARGETS):
        raise ValueError("Invalid rating")
    y = np.array([[r[k] for k in TARGETS] for r in rows], dtype=float)
    center = x.mean(axis=0)
    scale = np.maximum(x.std(axis=0), 1e-6)
    scale[len(NAMES):len(NAMES)+BINS] = .35
    z = _design(x, center, scale)
    tagged = [i for i, r in enumerate(rows) if r.get("tags")]
    for i in tagged:
        tags = rows[i]["tags"]
        if (not set(tags) <= TYPES.keys() or len(set(tags)) != len(tags)
                or ("Без шутки" in tags and len(tags) > 1)):
            raise ValueError("Invalid tags")
    axes = np.zeros((x.shape[1], len(CATEGORIES)))
    prior = np.zeros(len(CATEGORIES))
    offset = np.zeros(x.shape[1])
    if tagged:
        t = np.array([[k in rows[i]["tags"] for k in CATEGORIES] for i in tagged], float)
        prior = t.mean(axis=0)
        offset = z[tagged].mean(axis=0)
        a = z[tagged]-offset
        axes = a.T @ np.linalg.solve(a @ a.T + 20*np.eye(len(a)), t-prior)
    # Add category directions to both regressions without using human tags at inference.
    extra = z @ axes * 4
    weights = {}
    for name, design in (("plain", z), ("typed", np.column_stack((z, extra)))):
        coef = design.T @ np.linalg.solve(design @ design.T + 20*np.eye(len(z)), y-y.mean(axis=0))
        weights[name] = coef.tolist()
    version = EDITORIAL if editorial else ("dual-context-v1" if context else VERSION)
    return dict(version=version, categories=list(CATEGORIES), center=center.tolist(),
                scale=scale.tolist(), axes=axes.tolist(), offset=offset.tolist(),
                prior=prior.tolist(), bias=y.mean(axis=0).tolist(), weights=weights,
                count=len(rows), tagged=len(tagged))


def predict(model: dict, rows: list[dict]) -> list[dict]:
    if model["version"] not in (VERSION, "dual-context-v1", EDITORIAL) or model["categories"] != list(CATEGORIES):
        raise ValueError("Model version mismatch")
    x = _matrix(rows, model["version"] == "dual-context-v1", model["version"] == EDITORIAL)
    z = _design(x, np.asarray(model["center"]), np.asarray(model["scale"]))
    axes = np.asarray(model["axes"])
    tag_scores = (z-model["offset"]) @ axes + model["prior"]
    result = [{"types": dict(zip(CATEGORIES, scores.tolist()))} for scores in tag_scores]
    for name, design in (("plain", z), ("typed", np.column_stack((z, z @ axes * 4)))):
        scores = np.clip(design @ model["weights"][name] + model["bias"], 1, 10)
        for row, values in zip(result, scores):
            row[name] = dict(zip(TARGETS, values.tolist()))
    return result


def validate(rows: list[dict]) -> list[dict]:
    """Contiguous recording blocks or source IDs. All scaling uses training rows."""
    results = [{} for _ in rows]
    blocks = {r["block"] for r in rows}
    if len(blocks) < 2:
        raise ValueError("Need independent blocks")
    for block in blocks:
        train = [r for r in rows if r["block"] != block]
        test = [i for i, r in enumerate(rows) if r["block"] == block]
        model = fit(train)
        for i, p in zip(test, predict(model, [rows[i] for i in test]), strict=True):
            results[i] = dict(p, mean=dict(zip(TARGETS, model["bias"])),
                              common=CATEGORIES[int(np.argmax(model["prior"]))])
    return results
