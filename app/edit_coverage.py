"""Compare saved V1 source intervals against ranked, per-recording candidates."""
from math import isfinite

from app.edit_style import analyze


def merge(parts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    spans = []
    for a, b in sorted(parts):
        if not isfinite(a) or not isfinite(b) or a >= b:
            raise ValueError("Invalid source interval")
        if spans and a <= spans[-1][1]:
            a, end = spans.pop()
            b = max(b, end)
        spans.append((a, b))
    return spans


def compare(timeline: dict, pools: dict[int, list[dict]], threshold: float = .30) -> list[dict]:
    """Equal source and timeline fps. Prefer largest IoU, breaking ties by rank."""
    if not 0 < threshold <= 1:
        raise ValueError("Invalid threshold")
    groups = analyze(timeline, include_groups=True)["groups"]
    fps = float(timeline["fps"])
    results, edges = [], []
    for i, group in enumerate(groups):
        source = group[0]["source"]
        # Resolve holds have identical source endpoints; count that frame once.
        parts = merge([(min(c["a"], c["b"]) / fps,
                        (max(c["a"], c["b"]) + int(c["a"] == c["b"])) / fps)
                       for c in group])
        length = sum(b-a for a, b in parts)
        covered = []
        hits = []
        for rank, row in enumerate(pools[source], 1):
            start, end = row["start"], row["end"]
            if not isfinite(start) or not isfinite(end) or start >= end:
                raise ValueError("Invalid candidate")
            shared = [(max(a, start), min(b, end)) for a, b in parts if a < end and start < b]
            if not shared:
                continue
            covered.extend(shared)
            overlap = sum(b-a for a, b in shared)
            score = overlap / (length + end-start-overlap)
            hit = dict(rank=rank, iou=score, start=start, end=end)
            hits.append(hit)
            if score >= threshold:
                edges.append((-score, rank, i, source, hit))
        spans = merge(covered)
        results.append(dict(source=source, start=parts[0][0], end=parts[-1][1],
                            timeline=(group[0]["start"]-timeline["start"])/fps,
                            length=length, covered=sum(b-a for a, b in spans),
                            hits=hits, match=None))
    used = set()
    for _, rank, i, source, hit in sorted(edges):
        if (source, rank) not in used and results[i]["match"] is None:
            results[i]["match"] = hit
            used.add((source, rank))
    return results
