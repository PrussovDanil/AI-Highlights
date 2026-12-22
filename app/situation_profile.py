"""Small, class-balanced model of game involvement, not a cause detector."""
from math import exp, isfinite
from random import Random

from app.humor_feedback import CAUSES


def target(cause: str) -> int | None:
    if cause not in CAUSES:
        raise ValueError("Unknown label")
    if cause in ("Неясно", "Смеха нет", "Другое"):
        return None
    return int(cause in ("Игровое событие", "Игра и реплика"))


def margin(model: dict, features: dict) -> float:
    return model["bias"] + sum(w*features[k] for k, w in model["weights"].items())


def blind_sample(scores: list[float], per_quartile: int, seed: int) -> list[int]:
    """Sample positions from all rank quartiles, breaking ties before grouping."""
    if type(per_quartile) is not int or per_quartile < 1 or len(scores) < 4*per_quartile:
        raise ValueError("Insufficient scenes or invalid group size")
    if not all(map(isfinite, scores)):
        raise ValueError("Invalid score")
    rng = Random(seed)
    ranked = list(range(len(scores)))
    rng.shuffle(ranked)
    ranked.sort(key=scores.__getitem__, reverse=True)
    chosen = []
    for i in range(4):
        group = ranked[i*len(scores)//4:(i+1)*len(scores)//4]
        chosen.extend(rng.sample(group, per_quartile))
    rng.shuffle(chosen)
    return chosen


def fit(rows: list[tuple[dict, str]]) -> dict:
    """Regularized logistic regression on boolean observations with equal class mass."""
    pairs = [(x, target(label)) for x, label in rows if target(label) is not None]
    sizes = [sum(y == i for _, y in pairs) for i in (0, 1)]
    if not min(sizes):
        raise ValueError("Need both kinds of examples")
    weights = dict.fromkeys(pairs[0][0], 0.)
    if not weights or any(x.keys() != weights.keys() or not all(type(v) is bool for v in x.values())
                          for x, _ in pairs):
        raise ValueError("Expected matching boolean features")
    model = dict(bias=0., weights=weights, counts=sizes)
    for _ in range(100):
        errors = [(x, (.5/sizes[y])*(y-1/(1+exp(-margin(model, x))))) for x, y in pairs]
        model["bias"] += .5*sum(err for x, err in errors)
        for k in weights:
            weights[k] += .5*(sum(err for x, err in errors if x[k])-.15*weights[k])
    return model


def compare(rows: list[tuple[dict, str]]) -> dict:
    """Withhold one positive and one negative together. Ties earn half a point."""
    wins = ties = total = 0
    for i, (positive, a) in enumerate(rows):
        if target(a) != 1:
            continue
        for j, (negative, b) in enumerate(rows):
            if target(b) != 0:
                continue
            model = fit([r for n, r in enumerate(rows) if n not in (i, j)])
            diff = margin(model, positive)-margin(model, negative)
            wins += int(diff > 1e-9)
            ties += int(abs(diff) <= 1e-9)
            total += 1
    return dict(wins=wins, ties=ties, pairs=total, auc=(wins+.5*ties)/total if total else None)
