"""Paired background checks on overlapping six-second Deadlock HUD samples."""
from math import isclose, isfinite

from app.deadlock_sequences import sequence

LENGTHS = (4, 10, 20, 30)


def compare_windows(anchor: float, windows: list[dict], *,
                    max_gap: float | None = None) -> dict[int, list[dict]]:
    """Count each anchor once. Keep only the central four seconds of each tile.

    Eight tiles, starting 30.5 seconds before the anchor at a four-second stride,
    provide two frames for prior state and six frames for confirming a transition.
    Speech evidence from artificial tile boundaries is deliberately discarded.
    """
    if max_gap is not None and (not isfinite(max_gap) or max_gap <= 0):
        raise ValueError("Expected a positive maximum gap")
    visual = merge_windows(anchor, windows)
    result = {}
    for length in LENGTHS:
        found = sequence(dict(visual=visual, onset=anchor), [], lookback=length)
        steps = found["steps"] if found else []
        if steps and max_gap is not None and anchor-steps[-1]["at"] > max_gap:
            steps = []
        result[length] = steps
    return result


def merge_windows(anchor: float, windows: list[dict]) -> dict:
    """Return all observations, even where there is only one event."""
    if not isfinite(anchor) or anchor < 30.5 or len(windows) != 8:
        raise ValueError("Incomplete comparison window")
    keys = ("abilities", "event_links", "team_kills")
    merged = {key: [] for key in keys}
    for index, tile in enumerate(windows):
        start = anchor-30.5+4*index
        if not all(isclose(tile[k], t, abs_tol=1e-6, rel_tol=0)
                   for k, t in (("start", start), ("end", start+6))):
            raise ValueError("Misaligned HUD window")
        for key in keys:
            for item in tile[key]:
                at = item["at"]
                if not start <= at < start+6:
                    raise ValueError("Event outside HUD window")
                # Compare in relative time to avoid floating point errors at seams.
                offset = round(at-anchor, 6)
                if -30+4*index <= offset < min(0, -26+4*index):
                    merged[key].append(dict(item, at=anchor+offset))
    return dict(merged, start=anchor-30, end=anchor+1)


def paired_counts(pairs: list[tuple[dict, dict]]) -> dict[int, dict[str, int]]:
    """Background hits are not ground truth for the cause of real laughter."""
    if not pairs:
        raise ValueError("No paired windows")
    result = {}
    for length in LENGTHS:
        hits = [(bool(a[length]), bool(b[length])) for a, b in pairs]
        result[length] = dict(total=len(hits), reactions=sum(a for a, _ in hits),
                              background=sum(b for _, b in hits),
                              reaction_only=sum(a and not b for a, b in hits),
                              background_only=sum(b and not a for a, b in hits))
    return result
