"""Optional, local recording descriptors. Independent of scene ranking."""
from datetime import datetime
from math import isfinite
from pathlib import PureWindowsPath
import re

PURPOSES = ("обычная", "досъёмка", "экспериментальная")
PARTIES = ("с друзьями", "один")


def obs_clock(path: str) -> str | None:
    name = PureWindowsPath(path).stem
    if not re.fullmatch(r"\d{4}-\d\d-\d\d \d\d-\d\d-\d\d", name):
        return None
    try:
        return datetime.strptime(name, "%Y-%m-%d %H-%M-%S").strftime("%H:%M:%S")
    except ValueError:
        return None


def recording_context(manifest: dict, *, purpose: str | None = None,
                      party: str | None = None, clock: str | None = None) -> dict:
    if purpose not in (*PURPOSES, None) or party not in (*PARTIES, None):
        raise ValueError("Unknown recording label")
    if clock is None:
        clock = manifest.get("local_start")
        uid = manifest.get("uid")
        if clock is None and isinstance(uid, str) and uid.startswith("local:"):
            clock = obs_clock(uid[6:])
    if clock is not None:
        if not re.fullmatch(r"\d\d:\d\d:\d\d", clock):
            raise ValueError("Expected HH:MM:SS")
        datetime.strptime(clock, "%H:%M:%S")
    return dict(local_start=clock, purpose=purpose, party=party)


def moment_clock(context: dict, seconds: float) -> str | None:
    if not isfinite(seconds) or seconds < 0:
        raise ValueError("Invalid scene offset")
    if context["local_start"] is None:
        return None
    h, m, s = map(int, context["local_start"].split(":"))
    total = (h*3600 + m*60 + s + int(seconds)) % 86400
    return f"{total//3600:02}:{total//60%60:02}:{total%60:02}"
