"""Resolve one preview launch without mixing counters from another run."""
import json
from pathlib import Path
import time

from app import checked, review_offer
from app.notify_state import local_time, tail
from app.recording_cache import signature

EMOTION = "workspace.emotion20"


def details(cmd: str, now: float, stamp: float, paths: list[Path]) -> str:
    if len(paths) != 1:
        return "Нет данных текущей подборки."
    plan = paths[0]
    folder = plan.parent
    rows = json.loads(plan.read_bytes())
    if not isinstance(rows, list) or not 1 <= len(rows) <= 20 or signature(rows)[:20] != folder.name:
        return "Нет проверенного плана."
    total = len(rows)
    count = sum((folder/f"{i:02}.mp4").is_file() for i in range(1, total+1))
    page = folder/"review.html"
    ready = count == total and page.is_file() and page.stat().st_mtime >= plan.stat().st_mtime
    lines = []
    if cmd in ("progress", "status"):
        lines.append("Подборка готова" if ready else "Подготовка превью")
        lines.append(f"Превью {count}/{total} · {100*count//total}%")
    if cmd == "progress":
        return "\n".join(lines)
    samples = tail(folder/"samples.jsonl")
    sample = samples[-1] if samples else {}
    t = sample.get("t", 0)
    if t >= stamp and t <= now+5:
        if cmd in ("status", "memory") and sample.get("ram_free_mib") is not None:
            lines.append(f"Свободно RAM {sample['ram_free_mib']} МиБ")
        if cmd in ("status", "temperature") and sample.get("cpu_c") is not None:
            lines.append(f"CPU {sample['cpu_c']} °C · GPU {sample.get('gpu_c', '—')} °C")
            if sample.get("gpu_percent") is not None:
                lines.append(f"Загрузка GPU {sample['gpu_percent']}%")
        lines.append(f"Последний замер · {local_time(t)}")
    elif not lines:
        lines.append("Нет замеров этого запуска.")
    return "\n".join(lines)


def preview_reply(cmd: str) -> str:
    roots = review_offer.ROOTS
    try:
        legacy = not checked.LAUNCH.exists()
        if legacy:
            plans = [(p.stat().st_mtime, m, p) for m, root in roots.items()
                     for p in (Path("workspace")/root).glob("*/plan.json")]
            if not plans:
                return ""
            stamp, module, path = max(plans)
            paths = [path]
        else:
            data = json.loads(checked.LAUNCH.read_bytes())
            module, stamp = data["module"], data["started"]
            storage = "workspace.gap20" if module == EMOTION else module
            root = Path("workspace")/roots[storage]
            paths = [p for p in root.glob("*/plan.json") if p.stat().st_mtime >= stamp
                     and ("selection" not in data or data["selection"] == p.parent.name)]
        label = "Эмоциональные реакции без меток смеха" if module == EMOTION else checked.LABELS[module]
        if not local_time(stamp):
            return ""
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    header = f"Последний запуск · {label}\n"
    if cmd == "status":
        if legacy:
            header += "По времени записи плана · "
        header += f"{local_time(stamp)} (время ПК)\n"
    try:
        return header + details(cmd, time.time(), stamp, paths)
    except (OSError, ValueError, KeyError, TypeError):
        return header + "Нет данных текущей подборки."
