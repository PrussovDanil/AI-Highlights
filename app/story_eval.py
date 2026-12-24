"""Pairwise agreement with editorial ratings, independent of input order."""

from collections.abc import Iterable
from dataclasses import dataclass
from itertools import combinations
from math import isfinite


@dataclass(frozen=True)
class Agreement:
    wins: int
    ties: int
    losses: int

    @property
    def rate(self) -> float | None:
        total = self.wins + self.ties + self.losses
        return (self.wins + self.ties / 2) / total if total else None


def agreement(
    rows: Iterable[tuple[str, int | None, float | None]], *, within_recording: bool
) -> Agreement:
    """Compare different author scores. Represent missing scores as None."""
    valid = []
    for source, target, score in rows:
        if target is None or score is None:
            continue
        if not source or type(target) is not int or not 1 <= target <= 10:
            raise ValueError("Invalid recording or editorial score")
        if type(score) not in (int, float) or not isfinite(score):
            raise ValueError("Invalid prediction")
        valid.append((source, target, score))
    wins = ties = losses = 0
    for (a, x, p), (b, y, q) in combinations(valid, 2):
        if x == y or (within_recording and a != b):
            continue
        if p == q:
            ties += 1
        elif (p > q) == (x > y):
            wins += 1
        else:
            losses += 1
    return Agreement(wins, ties, losses)
