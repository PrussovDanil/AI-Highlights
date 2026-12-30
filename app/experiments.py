"""Local experiment definitions. Only explicit workspace runs opt into Telegram."""
import json
from pathlib import Path
import re

from app.recording_cache import atomic_json

CONFIG = Path("workspace/experiments")
RUNS = Path("workspace/experiment-runs")
DEFAULTS = {
    "workspace.dialogue20": dict(title="Поиск смешных диалогов", root="silent-dialogue-v1"),
    "workspace.dialogue_pair": dict(title="Сравнение диалогов и реакций", root="silent-dialogue-v1"),
    "workspace.emotion20": dict(title="Эмоциональные реакции без меток смеха", root="gap20-v1"),
    "workspace.gap20": dict(title="Проверка пропусков", root="gap20-v1"),
    "workspace.laugh20": dict(title="Проверка срабатываний смеха", root="laugh20-v1",
                              question="Слышен ли смех около 4-й секунды? Даже короткий смешок считается.",
                              options=["Есть смех", "Нет смеха", "Не уверен"]),
}


def validate(data: dict) -> dict:
    def text(value: object, size: int) -> bool:
        return isinstance(value, str) and 0 < len(value.strip()) <= size and value.isprintable()

    if (not isinstance(data, dict) or set(data) - {"title", "root", "question", "options"}
            or not text(data.get("title"), 64)
            or not isinstance(data.get("root"), str)
            or not re.fullmatch("[a-zA-Z0-9_-]{1,64}", data["root"])):
        raise ValueError("Invalid experiment")
    if "options" in data or "question" in data:
        options = data.get("options")
        if (not text(data.get("question"), 180) or not isinstance(options, list)
                or not 2 <= len(options) <= 10 or not all(text(s, 26) for s in options)
                or len({s.strip().casefold() for s in options}) != len(options)):
            raise ValueError("Invalid review choices")
    return data


def definition(module: str) -> dict | None:
    if module in DEFAULTS:
        return DEFAULTS[module]
    if not re.fullmatch(r"workspace\.[a-z][a-z0-9_]{0,63}", module):
        return None
    path = CONFIG/(module.split(".")[1]+".json")
    if not path.exists():
        return None
    return validate(json.loads(path.read_bytes()))


def run_path(since: int) -> Path:
    return RUNS/f"{since}.json"


def record(module: str, since: int, latest: Path) -> None:
    spec = definition(module)
    if not spec:
        return
    data = dict(module=module, started=since/1e9, run=since, spec=spec)
    atomic_json(run_path(since), data)
    atomic_json(latest, data)


def finish(module: str, since: int, code: int, seconds: float) -> None:
    path = run_path(since)
    if not path.is_file():
        return
    data = json.loads(path.read_bytes())
    if data["module"] == module and data["run"] == since:
        data.update(code=code, seconds=int(seconds))
        atomic_json(path, data)
