"""Offline prediction of strong editing candidates, holding out whole recordings."""

from collections.abc import Sequence


def held_out_scores(
    features: Sequence[Sequence[float]], strong: Sequence[bool], recordings: Sequence[str]
) -> list[float]:
    """Fit a ridge logistic model per fold. Only training rows set normalization."""
    import numpy as np

    x = np.asarray(features, dtype=float)
    if (x.ndim != 2 or not x.shape[1] or not np.isfinite(x).all()
            or len(x) != len(strong) or len(x) != len(recordings)
            or any(type(y) is not bool for y in strong)
            or any(not isinstance(r, str) or not r.strip() for r in recordings)
            or len(set(recordings)) < 2):
        raise ValueError("Expected finite features and labelled rows from multiple recordings")
    groups = np.asarray(recordings)
    labels = np.asarray(strong, dtype=float)
    result = np.empty(len(x))
    for source in sorted(set(recordings)):
        test = groups == source
        train = x[~test]
        y = labels[~test]
        result[test] = predict_edits(train, y.astype(bool).tolist(), x[test])
    return result.tolist()


def predict_edits(
    training: Sequence[Sequence[float]], labels: Sequence[bool], candidates: Sequence[Sequence[float]]
) -> list[float]:
    """Score new scenes without assigning placeholder labels to them."""
    import numpy as np

    train = np.asarray(training, dtype=float)
    new = np.asarray(candidates, dtype=float)
    if (train.ndim != 2 or not train.size or len(train) != len(labels)
            or any(type(v) is not bool for v in labels) or not np.isfinite(train).all()):
        raise ValueError("Invalid labelled features")
    if not len(candidates):
        return []
    if new.ndim != 2 or new.shape[1] != train.shape[1] or not np.isfinite(new).all():
        raise ValueError("Invalid candidate features")
    x = np.vstack((train, new))
    y = np.asarray(labels, dtype=float)
    if y.min() == y.max():
        return [float((y.sum() + 1) / (len(y) + 2))] * len(new)
    sd = train.std(axis=0)
    z = (x - train.mean(axis=0)) / np.where(sd > 1e-8, sd, 1)
    z[:, sd <= 1e-8] = 0
    design = np.column_stack((np.ones(len(x)), z.clip(-4, 4)))
    a = design[:len(train)]
    coef = np.zeros(a.shape[1])
    penalty = np.diag([0.0] + [5.0] * x.shape[1])
    for _ in range(30):
        p = 1 / (1 + np.exp(-(a @ coef).clip(-30, 30)))
        grad = a.T @ (p - y) + penalty @ coef
        hessian = (a.T * (p * (1 - p))) @ a + penalty
        step = np.linalg.solve(hessian, grad)
        coef -= step
        if np.max(np.abs(step)) < 1e-8:
            break
    result = 1 / (1 + np.exp(-(design[len(train):] @ coef).clip(-30, 30)))
    return result.tolist()
