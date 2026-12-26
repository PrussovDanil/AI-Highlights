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
        if y.min() == y.max():
            result[test] = (y.sum() + 1) / (len(y) + 2)
            continue
        sd = train.std(axis=0)
        z = (x - train.mean(axis=0)) / np.where(sd > 1e-8, sd, 1)
        z[:, sd <= 1e-8] = 0
        design = np.column_stack((np.ones(len(x)), z.clip(-4, 4)))
        a = design[~test]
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
        result[test] = 1 / (1 + np.exp(-(design[test] @ coef).clip(-30, 30)))
    return result.tolist()
