"""Bounded, single-line progress from existing monitor samples."""
import math
from pathlib import Path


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
    cpu = "" if stale else f"CPU {sample['cpu_c']}° GPU {sample['gpu_c']}°"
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
        return f"{stage} {done}/{total} {info or state} {cpu} {p['label']}"[:width]
    full = int(size * ratio)
    return f"{left} [{'#' * full}{'-' * (size - full)}] {right}"
