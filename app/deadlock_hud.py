"""Experimental respawn panel timing for the standard 16:9 Deadlock HUD."""
from math import isfinite

from app.video_motion import FPS, FRAMES, HEIGHT, WIDTH


def _panel(frame: memoryview) -> bool:
    # At 384x216 the red label is 42x10, with pale letters and dark margins.
    def red(x: int, y: int) -> bool:
        i = (y*WIDTH+x)*3
        return frame[i] > 160 and frame[i+1] < 100 and frame[i+2] < 100

    inside = sum(red(x, y) for y in range(159, 169) for x in range(162, 204))
    if inside < 330:
        return False
    border = sum(red(x, y) for y in (155, 173) for x in range(162, 204))
    return border < 25


def respawn(rgb: bytes, start: float, onset: float) -> dict:
    """Date a panel by its first frame, using two later frames to reject flashes."""
    stride = HEIGHT*WIDTH*3
    if (len(rgb) != FRAMES*stride or not isfinite(start) or not isfinite(onset)
            or not 0 <= start <= onset < start+FRAMES/FPS):
        raise ValueError("Invalid video or laugh timing")
    data = memoryview(rgb)
    flags = [_panel(data[i*stride:(i+1)*stride]) for i in range(FRAMES)]
    for i in range(FRAMES-2):
        if all(flags[i:i+3]):
            # Require two clear frames before the panel appears. A timer already
            # visible at the beginning does not establish when the player died.
            when = start+i/FPS
            if i < 2 or any(flags[:i]):
                return dict(state="already_visible", at=None)
            return dict(state="before" if when < onset else "after", at=when)
    return dict(state="not_detected", at=None)
