"""Resolve one preview launch without mixing counters from another run."""
import json
from pathlib import Path
import time

from app import checked, experiments, review_offer
from app.notify_state import local_time, tail
from app.recording_cache import signature


def eta(done: int, total: int, seconds: float) -> str:
    if done < 2 or total <= done or seconds <= 0:
        return ""
    minutes = max(1, round((total-done)*seconds/done/60))
    return f"Осталось примерно {minutes} мин"


def counters(root: Path, stamp: float, cmd: str) -> str:
    progress = root/"progress.json"
    lines = []
    if progress.exists() and progress.stat().st_mtime >= stamp and cmd in ("status", "progress"):
        data = json.loads(progress.read_bytes())
        done, total = data["done"], data["total"]
        if type(done) is int and type(total) is int and 0 <= done <= total and total > 0:
            lines.append(f"Выполнено {done}/{total} · {100*done//total}%")
            initial = data.get("initial", 0)
            if type(initial) is int and 0 <= initial <= done:
                lines.append(eta(done-initial, total-initial, progress.stat().st_mtime-stamp))
    if cmd != "progress":
        lines.extend(sensors(root, stamp, time.time(), cmd))
    return "\n".join(filter(None, lines)) or "Нет данных текущей подборки."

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
        times = [p.stat().st_mtime for p in (folder/f"{i:02}.mp4" for i in range(1, total+1))
                 if p.exists() and p.stat().st_mtime >= stamp]
        if times and not ready:
            estimate = eta(len(times), len(times)+total-count, max(times)-stamp)
            if estimate:
                lines.append(estimate)
    if cmd != "progress":
        lines.extend(sensors(folder, stamp, now, cmd))
    return "\n".join(lines)


def sensors(folder: Path, stamp: float, now: float, cmd: str) -> list[str]:
    lines = []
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
    elif cmd != "status":
        lines.append("Нет замеров этого запуска.")
    return lines


def preview_reply(cmd: str) -> str:
    roots = review_offer.ROOTS
    result = ""
    root = None
    try:
        legacy = not checked.LAUNCH.exists()
        if legacy:
            plans = [(p.stat().st_mtime, m, p) for m, root in roots.items()
                     for p in (Path("workspace")/root).glob("*/plan.json")]
            if not plans:
                return ""
            stamp, module, path = max(plans)
            label = checked.LABELS[module]
            paths = [path]
        else:
            data = json.loads(checked.LAUNCH.read_bytes())
            module, stamp = data["module"], data["started"]
            spec = experiments.validate(data["spec"]) if "spec" in data else experiments.definition(module)
            if not spec:
                return ""
            label = spec["title"]
            root = Path("workspace")/roots.get(module, spec["root"])
            if type(data.get("run")) is int:
                run = experiments.run_path(data["run"])
                if run.exists():
                    code = json.loads(run.read_bytes()).get("code")
                    if code is not None:
                        result = ("Завершено" if not code else "Остановлено" if code in
                                  (130, -1073741510, 3221225786) else f"Ошибка (код {code})")
            paths = [p for p in root.glob("*/plan.json") if p.stat().st_mtime >= stamp
                     and ("selection" not in data or data["selection"] == p.parent.name)]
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
        if result and cmd in ("status", "progress"):
            header += result + "\n"
        if not paths and root:
            content = counters(root, stamp, cmd)
            if result and content == "Нет данных текущей подборки.":
                return header.strip()
        else:
            content = details(cmd, time.time(), stamp, paths)
        if result:
            content = "\n".join(line for line in content.splitlines()
                                 if not line.startswith(("Осталось примерно", "Подготовка превью")))
        return header + content
    except (OSError, ValueError, KeyError, TypeError):
        return header + "Нет данных текущей подборки."
