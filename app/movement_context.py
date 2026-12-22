"""Experimental motion hypotheses. Times are relative to the sampled video window."""
from math import isfinite
from statistics import median

import numpy as np

from app.relative_motion import FPS, WIDTH, central_paths


def _turns(pan: list[float]) -> list[int]:
    # Require several consistent samples on either side of a reversal.
    found = []
    for i in range(4, len(pan)-3):
        a, b = median(pan[i-4:i]), median(pan[i:i+4])
        if a*b < 0 and min(abs(a), abs(b)) >= 4 and (not found or i-found[-1] >= 6):
            found.append(i)
    return found


def _flashes(frames: list[dict], start: int, end: int) -> list[int]:
    pulses = []
    for i in range(max(start, 1), min(end+1, len(frames)-2)):
        now = frames[i]["light"]
        if (frames[i]["bright"] >= 12 and now-frames[i-1]["light"] >= 10
                and now-min(f["light"] for f in frames[i+1:i+3]) >= 6
                and (not pulses or i-pulses[-1] >= 3)):
            pulses.append(i)
    return pulses


def _pursuing(forward: list[bool], xs: list[float], widths: list[int]) -> bool:
    """Require sustained approach and a moving, consistently visible target."""
    mid = len(forward)//2
    early, late = sum(forward[:mid]), sum(forward[mid:])
    left, right = median(widths[:5]), median(widths[-5:])
    if min(early, late) < 2 or right < .75*left or max(left, right) > 2*min(left, right):
        return False
    # A single outlier or two alternating HUD icons should not imply chase.
    occupied = {round(x/3) for x in xs}
    if len(occupied) < 4 or max(xs)-min(xs) < 8:
        return False
    return early+late >= max(6, .20*len(forward))


def detect(flow: np.ndarray, frames: list[dict]) -> list[dict]:
    """Separate motion of the view, target tracking and weapon-area flashes."""
    if any(not isfinite(f["light"]) or f["bright"] < 0 or
           any(not 0 < w <= 384 for _, _, w in f["targets"]) for f in frames):
        raise ValueError("Invalid visual observation")
    points = [[(x, y) for x, y, w in f["targets"]] for f in frames]
    paths = central_paths(flow, points)
    pan, forward = [], []
    for row in flow:
        left, right = [float(x) if q >= .14 and abs(x) <= 24 and abs(y) <= 16 else 0.
                       for x, y, q in row[::2]]
        forward.append(left <= -1 and right >= 1 and right-left >= 5)
        pan.append(0. if left*right < 0 else max((left, right), key=abs))

    events = [dict(kind="turn", start=(i-4)/FPS, end=(i+4)/FPS, peak=i/FPS)
              for i in _turns(pan)]
    for path in paths:
        a, b = path[0][0], path[-1][0]
        if b-a < FPS or len(path) < .7*(b-a+1):
            continue
        xs = [x for _, x, _ in path]
        widths = [next(width for u, v, width in frames[i]["targets"] if (u, v) == (x, y))
                  for i, x, y in path]
        advances = sum(forward[a:b])
        lateral = sum(abs(v) >= 4 for v in pan[a:b])
        residual = sum(j == i+1 and abs(pan[i]) >= 4 and abs(x2-x1-pan[i]) >= 4
                       for (i, x1, _), (j, x2, _) in zip(path, path[1:]))
        center = WIDTH/2
        aimed = sum(abs(x-center) <= 25 for x in xs) >= len(xs)*.6
        flashes = _flashes(frames, a, b)
        base = dict(start=a/FPS, end=b/FPS, forward=advances, lateral=lateral,
                    residual=residual, flashes=[i/FPS for i in flashes])
        if aimed and _pursuing(forward[a:b], xs, widths):
            events.append(dict(base, kind="pursuit"))
        elif (aimed and b-a >= FPS*2 and min(xs) < center-5 and max(xs) > center+5
              and residual >= max(7, .55*lateral) and lateral >= .25*(b-a)):
            events.append(dict(base, kind="orbit"))
        elif aimed and len(flashes) >= 2 and lateral < .4*(b-a):
            events.append(dict(base, kind="fire"))
    return sorted(events, key=lambda e: e["start"])


def combine(events: list[dict], onset: float, laughter: list[dict],
            lines: list[dict], verdict: dict) -> dict:
    """ASR line times relative to onset. Laughter events use window time."""
    if not isfinite(onset) or onset < 0:
        raise ValueError("Bad reaction time")
    voices = sorted({s["role"] for s in laughter if s["category"] == "laughter"
                     and s["start"]-.05 <= onset <= s["end"]+.05})
    linked = []
    for event in events:
        a, b = event["start"], event["end"]
        if not 0 <= a < b or not isfinite(b):
            raise ValueError("Bad movement interval")
        near = [s["id"] for s in lines if a-1 <= onset+s["at"] <= b+2]
        close = bool(voices) and a <= onset <= b+3
        agrees = (close and verdict["cause"] in ("game", "both")
                  and int(verdict["line"]) in near)
        linked.append(dict(**event, near_lines=near, near_laugh=close, agreement=agrees))
    return dict(events=linked, voices=voices, dialogue=verdict["cause"],
                cause_confirmed=False)
