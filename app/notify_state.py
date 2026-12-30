"""Read technical counters only. Never send source names or log text."""
from pathlib import Path
from datetime import datetime
import json
from app.night_runtime import RAM_RELOAD, WHISPER_RELOAD_MIB

STAGES = ("Речь и паузы", "Звуковые события", "Расшифровка", "Движение",
          "Диалоги 4B", "Диалоги 8B", "Подготовка видео", "Анализ видео", "Подборка")
LABELS = {"ram": "Ожидание памяти", "cool": "Охлаждение", "stale": "Нет свежих показаний",
          "active": "Обработка", "ready": "Подборка готова", "stopped": "Обработка остановлена",
          "manual": "Остановлено вручную", "stall": "Долго нет прогресса",
          "start": "Обработка началась", "resume": "Обработка возобновилась",
          "stable": "Проверка готовности", "slow": "Замедление", "stopping": "Завершаю тест"}
DELAYS = {"ram": 600, "cool": 300, "stall": 900, "stale": 180}


def tail(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open("rb") as f:
        offset = max(0, f.seek(0, 2) - 128 * 1024)
        f.seek(offset)
        if offset:
            f.readline()
        rows = []
        for line in f:
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
        return rows


def local_time(stamp: object) -> str:
    if type(stamp) not in (float, int) or stamp <= 0:
        return ""
    try:
        return datetime.fromtimestamp(stamp).strftime("%d.%m.%Y %H:%M:%S")
    except (ValueError, OSError, OverflowError):
        return ""


def snapshot(folder: Path, now: float) -> dict:
    progress = json.loads((folder / "progress.json").read_bytes())
    index = int(progress["stage"].split("/")[0])
    if not 1 <= index <= len(STAGES):
        raise ValueError("Unexpected stage")
    samples = tail(folder / "samples.jsonl")
    started = progress.get("run_started") or (samples[-1].get("run_started") if samples else None)
    cooling = tail(folder / "cooling.jsonl")
    if cooling and (not samples or cooling[-1]["t"] > samples[-1]["t"]):
        samples = cooling
    latest = samples[-1] if samples else {}
    stamp = float(latest.get("t", progress["t"]))
    limit = WHISPER_RELOAD_MIB if index == 3 else RAM_RELOAD
    phase = latest.get("state")
    since = stamp
    for row in reversed(samples):
        if row["state"] != phase or since-row["t"] > 30 or row["t"] < progress["t"]:
            break
        since = row["t"]
    if (folder / "ready.json").exists():
        mode = "ready"
    elif (folder / "STOP").exists():
        mode = "manual" if (folder / "MANUAL").exists() else "stopped"
    elif now-stamp > 90:
        mode = "stale"
    elif phase == "waiting_ram":
        mode = "ram"
    elif phase == "pause" or (samples is cooling and phase != "ready"):
        mode = "cool"
    elif now-progress["t"] >= DELAYS["stall"]:
        mode, since = "stall", progress["t"]
    elif phase == "waiting_ready":
        mode = "stable"
    else:
        mode = "slow" if phase == "slow" else "active"
    if mode == "stale":
        since = stamp
    return dict(stage=index, done=int(progress["done"]), total=int(progress["total"]),
                run_started=started,
                mode=mode, since=since, stamp=stamp, limit=limit, ram=latest.get("ram_free_mib"),
                cpu=latest.get("cpu_c", latest.get("cpu")), gpu=latest.get("gpu_c", latest.get("gpu")),
                load=latest.get("gpu_percent"), elapsed=max(0, int(now-progress["t"])))


def transition(s: dict, previous: dict, now: float) -> tuple[str, dict]:
    state = previous.copy()
    mode = s["mode"]
    if mode in ("ready", "manual", "stopped"):
        return ("" if state.get("sent") == mode else mode), {"sent": mode}
    if state.get("sent") in ("ready", "manual", "stopped") or not state:
        state = {"sent": "start"}
        if mode not in DELAYS or now-s["since"] < DELAYS[mode]:
            return "start", state
    if mode in DELAYS:
        if state.get("sent") != mode and now-s["since"] >= DELAYS[mode]:
            return mode, {"sent": mode}
    elif mode in ("active", "slow") and state.get("sent") in DELAYS:
        return "resume", {"sent": "resume"}
    return "", state


def render(s: dict, now: float, command: str = "status", event: str = "") -> str:
    stage, mode = s["stage"], s["mode"]
    title = LABELS[event or mode]
    lines = [f"AI Highlights · {title}", f"{stage}/9 · {STAGES[stage-1]}"]
    if command == "status" and not event:
        start = local_time(s.get("run_started"))
        if start:
            lines.append(f"Запуск обработки · {start}")
    if event == "start" and mode != "active":
        lines.append(LABELS[mode])
    if command in ("status", "progress"):
        n, total = s["done"], s["total"]
        if total:
            count = min(10, n*10//total)
            lines.append("■"*count + "□"*(10-count) + f"  {n}/{total} · {n*100//total}%")
        if mode not in ("ready", "manual", "stopped"):
            lines.append(f"Последнее изменение прогресса {s['elapsed']//60} мин назад")
    if command in ("status", "memory") and s["ram"] is not None:
        lines.append(f"Свободно RAM {s['ram']} МиБ")
        if mode in ("ram", "stable"):
            lines.append(f"Для запуска нужно {s['limit']} МиБ")
            if s["ram"] < s["limit"]:
                lines.append(f"Не хватает {s['limit']-s['ram']} МиБ")
    if command in ("status", "temperature") and s["cpu"] is not None:
        lines.append(f"CPU {s['cpu']} °C · GPU {s['gpu']} °C")
        if s["load"] is not None:
            lines.append(f"Загрузка GPU {s['load']}%")
    if now-s["stamp"] > 30 or mode in ("ready", "manual", "stopped"):
        lines.append(f"Последний замер {max(0, int(now-s['stamp']))} с назад")
    return "\n".join(lines)
