"""Describe source-contiguous sequences in a saved Resolve timeline map."""
import argparse
import json
import math
from pathlib import Path
from statistics import median


def analyze(data: dict, *, gap_seconds: float = 3.0, include_groups: bool = False) -> dict:
    fps = float(data["fps"])
    if not math.isfinite(fps) or fps <= 0 or not 0 <= gap_seconds <= 30:
        raise ValueError("Invalid frame rate or gap")
    clips = sorted((x for x in data["items"] if x["enabled"] and x["track"] == "v1"),
                   key=lambda x: x["start"])
    if not clips or any(x["end"] <= x["start"] for x in clips):
        raise ValueError("Expected nonempty V1 intervals")
    # Stop at the first long break on V1. This is an estimate, not an export range.
    boundary = next((i for i in range(1, len(clips))
                     if clips[i]["start"] - clips[i-1]["end"] > 5 * fps), len(clips))
    main = clips[:boundary]
    tail = main[-1]
    repeats = 0
    if tail["exact"] and tail["a"] != tail["b"]:
        span = sorted((tail["a"], tail["b"]))
        next_start = tail["end"]
        for clip in reversed(main):
            if (not clip["exact"] or clip["source"] != tail["source"]
                    or clip["end"] != next_start or clip["end"] - clip["start"] != tail["end"] - tail["start"]
                    or any(abs(a-b) > 1 for a, b in zip(sorted((clip["a"], clip["b"])), span))):
                break
            repeats += 1
            next_start = clip["start"]
    if repeats < 3:
        repeats = 0
    groups: list[list[dict]] = []
    cuts = []
    previous = None
    for clip in main[:len(main)-repeats]:
        if not clip["exact"] or clip["source"] is None:
            previous = None
            continue
        if (previous is None or previous["source"] != clip["source"]
                or previous["end"] != clip["start"]
                or abs(clip["a"] - previous["b"]) > gap_seconds * fps):
            groups.append([])
        groups[-1].append(clip)
        cuts.append((clip["end"] - clip["start"]) / fps)
        previous = clip
    lengths = [(g[-1]["end"] - g[0]["start"]) / fps for g in groups]
    result = dict(v1_seconds=(tail["end"] - data["start"]) / fps,
                detached=len(clips) - boundary, repeat_count=repeats,
                repeat_seconds=repeats * (tail["end"] - tail["start"]) / fps,
                cuts=len(cuts), cut_median=median(cuts) if cuts else None,
                sequences=len(groups), sequence_median=median(lengths) if lengths else None,
                lengths=lengths)
    if include_groups:
        result["groups"] = groups
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("timeline", type=Path)
    parser.add_argument("--gap", type=float, default=3.0)
    args = parser.parse_args()
    try:
        print(json.dumps(analyze(json.loads(args.timeline.read_bytes()), gap_seconds=args.gap)))
    except (ValueError, TypeError, KeyError, OSError) as exc:
        parser.error(str(exc))
