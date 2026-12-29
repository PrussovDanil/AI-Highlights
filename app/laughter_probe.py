"""Experimental recall checks for individual YAMNet voice tracks."""
from collections.abc import Iterable
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Patch:
    start: float
    laugh: float
    speech: float
    shout: float
    cough: float

    def __post_init__(self) -> None:
        if not isfinite(self.start) or self.start < 0 or not all(
            0 <= x <= 1 for x in (self.laugh, self.speech, self.shout, self.cough)
        ):
            raise ValueError("Invalid patch time or class score")


def rescue(track: Iterable[Patch], *, require_repeat: bool = False) -> bool:
    """Use one clip and one speaker at a time. Never veto an existing detection."""
    found = False
    previous = None
    last = None
    for frame in track:
        if last is not None and frame.start <= last:
            raise ValueError("Expected increasing patch times")
        last = frame.start
        if frame.laugh >= .05:
            found = True
            continue
        if frame.laugh < .02 or max(frame.cough, frame.shout) >= frame.laugh:
            continue
        repeated = previous is not None and frame.start - previous <= .481
        if repeated or (not require_repeat and frame.speech < .9):
            found = True
        previous = frame.start
    return found
