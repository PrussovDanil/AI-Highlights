"""Possible red health indicators in the central play area, not player IDs."""
import numpy as np


def markers(rgb: np.ndarray) -> list[tuple[float, float]]:
    return [(x, y) for x, y, _ in indicators(rgb)]


def indicators(rgb: np.ndarray) -> list[tuple[float, float, int]]:
    if rgb.shape != (216, 384, 3) or rgb.dtype != np.uint8:
        raise ValueError("Expected 384x216 RGB")
    r, g, b = rgb[46:147, 91:293].astype(np.int16).transpose(2, 0, 1)
    red = (r > 135) & (r-g > 78) & (r-b > 80)
    candidates = []
    for y in np.flatnonzero(red.sum(axis=1) >= 8):
        xs = np.flatnonzero(red[y])
        for run in np.split(xs, np.where(np.diff(xs) > 3)[0]+1):
            if len(run) < 8:
                continue
            width = int(run[-1]-run[0]+1)
            if not 9 <= width <= 52 or len(run) < .55*width:
                continue
            band = red[max(0,y-12):y+13, run[0]:run[-1]+1].sum(axis=1)
            if (band >= width*.45).sum() < 2 or (band >= width*.45).sum() > width*.65:
                continue
            candidates.append((width, (float(run[0]+run[-1])/2+91)/1.5, (y+46)/1.5))
    result = []
    for width, x, y in sorted(candidates, reverse=True):
        if all(abs(x-a) > 10 or abs(y-b) > 9 for a, b, _ in result):
            result.append((round(x, 1), round(float(y), 1), width))
    return result


def observation(rgb: np.ndarray) -> dict:
    """Track marker width and light around the weapon relative to the rest of the view."""
    targets = indicators(rgb)
    light = rgb.astype(np.float32).mean(axis=2)
    muzzle = light[102:150, 121:188]
    return dict(targets=targets, light=round(float(muzzle.mean()-light[50:160, 70:300].mean()), 2),
                bright=int((muzzle > 205).sum()))


def exclude_badge(frames: list[dict]) -> list[dict]:
    """Ignore the persistent red status icon just above the crosshair."""
    def badge(point: tuple) -> bool:
        x, y, _ = point
        return abs(x-128) <= 13 and 34 <= y <= 43

    visible = [any(map(badge, f["targets"])) for f in frames]
    result = []
    for i, frame in enumerate(frames):
        persistent = sum(visible[max(i-5, 0):i+6]) >= 5
        # The player's own shoulder and weapon occupy the lower left.
        result.append(dict(frame, targets=[p for p in frame["targets"]
                                           if not (persistent and badge(p))
                                           and not (p[0] < 113 and p[1] >= 82)]))
    return result
