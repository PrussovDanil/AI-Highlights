"""Descriptive timeline measurements. All times are in seconds."""

from collections.abc import Iterable
from math import isfinite


def internal_pauses(
    spans: Iterable[tuple[float, float]], start: float, end: float, minimum: float = 0.5
) -> list[tuple[float, float]]:
    """Find gaps between recognized words across speakers, excluding edge silence."""
    if not all(map(isfinite, (start, end, minimum))) or end <= start or minimum < 0:
        raise ValueError("Invalid measurement window or pause threshold")
    clipped = []
    for left, right in spans:
        if not isfinite(left) or not isfinite(right) or right < left:
            raise ValueError("Invalid speech interval")
        left, right = max(start, left), min(end, right)
        if right > left:
            clipped.append((left, right))

    gaps = []
    previous = None
    for left, right in sorted(clipped):
        if previous is not None and left > previous and left - previous >= minimum:
            gaps.append((previous, left))
        previous = right if previous is None else max(previous, right)
    return gaps
