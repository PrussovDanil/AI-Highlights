"""Bounded, single-line progress from existing monitor samples."""
import ctypes
import math
from ctypes import wintypes
from pathlib import Path

from app.resources import CPU_SLOW_C, DEFAULT_GPU_LOAD, GPU_SLOW_C


class CpuLoad:
    """Whole-system busy time between Windows samples. No extra polling thread."""
    def __init__(self) -> None:
        self.previous: tuple[int, int] | None = None

    def update(self, idle: int, kernel: int, user: int) -> int | None:
        # GetSystemTimes includes idle time in kernel time.
        total = kernel + user
        previous, self.previous = self.previous, (idle, total)
        if previous is None:
            return None
        delta, rest = total - previous[1], idle - previous[0]
        if delta <= 0 or not 0 <= rest <= delta:
            return None
        return round(100 * (delta - rest) / delta)

    def read(self) -> int | None:
        counters = [wintypes.FILETIME() for _ in range(3)]
        try:
            if ctypes.windll.kernel32.GetSystemTimes(*(ctypes.byref(t) for t in counters)):
                return self.update(*[(t.dwHighDateTime << 32) | t.dwLowDateTime for t in counters])
        except (AttributeError, OSError):
            pass
        self.previous = None
        return None


def telemetry(sample: dict) -> str:
    parts = []
    for name in ("cpu", "gpu"):
        percent = sample.get(name + "_percent")
        usage = f"{percent}%" if percent is not None else "—"
        parts.append(f"{name.upper()} {sample[name + '_c']}° {usage}")
    return " | ".join(parts)


def slow_reason(sample: dict) -> str:
    reasons = []
    if sample["cpu_c"] >= CPU_SLOW_C:
        reasons.append("нагрев CPU")
    if sample["gpu_c"] >= GPU_SLOW_C:
        reasons.append("нагрев GPU")
    if sample.get("gpu_percent", 0) > sample.get("gpu_slow_percent", DEFAULT_GPU_LOAD):
        reasons.append("загрузка GPU")
    return "Замедление" + (" · " + ", ".join(reasons) if reasons else "")


def resume_gate(folder: Path, resume: bool) -> None:
    """Call only after acquiring the run lock and verifying the source."""
    marker = folder / "STOP"
    if marker.exists():
        if not resume:
            raise RuntimeError("Обработка остановлена. Для продолжения укажите resume.")
        marker.unlink()


def progress_line(p: dict, sample: dict, now: float, width: int = 100) -> str:
    done, total = p["i"], p["total"]
    if not 0 <= done <= total or width < 1:
        raise ValueError("Invalid progress")
    stale = not {"t", "cpu_c", "gpu_c"} <= sample.keys() or now - sample["t"] > 15
    mode = sample.get("state", "")
    state = {"waiting_ram": "RAM", "slow": "Замедление", "pause": "Охлаждение"}.get(mode, "")
    info = p.get("info", "")
    if "manual_stop" in info:
        info = "Стоп"
    if stale and not info:
        info = "Нет свежих данных"
    cpu = "" if stale else telemetry(sample)
    if mode == "slow" and not stale:
        state = slow_reason(sample)
    ratio = done / total if total else 1
    stage = f"{p['step'] + 1}/7"
    eta = ""
    count = done - p.get("initial", done)
    if count > 0 and total > done and not info and mode == "ready":
        seconds = max(0, now - p["started"]) * (total - done) / count
        eta = f" ~{math.ceil(seconds / 60)} мин"
    left = f"{stage} {p['label']}"
    right = f"{done}/{total} {ratio:.0%} {cpu} {info or state}{eta}".rstrip()
    size = min(24, width - len(left) - len(right) - 4)
    if size < 4:
        compact = f"{stage} {done}/{total} {ratio:.0%} {cpu} {info or state}{eta}".rstrip()
        if len(compact) > width:
            compact = f"{cpu} {info or state} {done}/{total}".strip()
        return compact[:width]
    full = int(size * ratio)
    return f"{left} [{'#' * full}{'-' * (size - full)}] {right}"
