"""Temporal gaps between two transcripts of one voice track, not word accuracy."""
from collections.abc import Sequence
from math import isfinite


def missing_segments(
    segments: Sequence[tuple[float, float]],
    words: Sequence[tuple[float, float]],
    *,
    offset: float,
    duration: float,
    tolerance: float = 0.0,
) -> list[int]:
    """Find absolute segments with no local word in the padded interval.

    Segments may overlap. Word timestamps must be ordered within the audio window.
    The caller supplies one recording and one voice track per comparison.
    """
    if not all(isfinite(v) for v in (offset, duration, tolerance, offset + duration)):
        raise ValueError("Non-finite timing")
    if offset < 0 or duration <= 0 or not 0 <= tolerance <= duration:
        raise ValueError("Invalid window")
    previous = 0.0
    for a, b in words:
        if not previous <= a < b <= duration:
            raise ValueError("Invalid word interval")
        previous = b

    missing = []
    for i, (a, b) in enumerate(segments):
        if not offset <= a < b <= offset + duration:
            raise ValueError("Segment outside window")
        if not any(a - offset - tolerance < end and start < b - offset + tolerance
                   for start, end in words):
            missing.append(i)
    return missing
