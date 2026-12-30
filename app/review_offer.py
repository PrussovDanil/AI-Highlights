"""Local folders eligible for opt-in Telegram review."""
import json
from pathlib import Path
import re

from app import experiments
from app.recording_cache import atomic_json, signature

ROOTS = {k: v["root"] for k, v in experiments.DEFAULTS.items()}
ACTIVE = Path("secrets/notify-review.json")


def clip(folder: Path, index: int) -> Path:
    path = folder / f"{index+1:02}.mp4"
    if (path.resolve() != path.absolute() or not path.is_file()
            or not 0 < path.stat().st_size < 48_000_000):
        raise ValueError("Invalid preview")
    return path


def collection(module: str, key: str, spec: dict | None = None) -> Path:
    if not re.fullmatch("[a-f0-9]{20}", key):
        raise ValueError("Invalid selection")
    config = spec or experiments.definition(module)
    if not config:
        raise ValueError("Unknown experiment")
    return Path("workspace") / experiments.validate(config)["root"] / key


def prepare(module: str, key: str, owner: int, bot: int, messages: list[int] | None = None,
            active: Path = ACTIVE, spec: dict | None = None) -> dict:
    spec = spec or experiments.definition(module)
    folder = collection(module, key, spec)
    rows = json.loads((folder/"plan.json").read_bytes())
    if (signature(rows)[:20] != key or not 1 <= len(rows) <= 20 or
            any(not 0 < r["end"]-r["start"] <= 60 for r in rows)):
        raise ValueError("Invalid review")
    if messages is not None and (len(messages) != len(rows) or
                                 any(type(m) is not int or m <= 0 for m in messages)):
        raise ValueError("Invalid messages")
    binding = signature([owner, bot])
    path = active.with_name(f"review-{key}.json")
    if not path.exists():
        sizes = [clip(folder, i).stat().st_size for i in range(len(rows))]
        atomic_json(path, dict(binding=binding, module=module, selection=key, sizes=sizes, spec=spec,
                               messages=messages or [None]*len(rows), index=0, current=0,
                               answers=[dict(answer=None, note="") for _ in rows],
                               pending=False, note=False))
    state = json.loads(path.read_bytes())
    if state["binding"] != binding or state["module"] != module:
        raise ValueError("Different binding")
    if state.get("spec", spec) != spec:
        raise ValueError("Selection already has different questions")
    label = "Продолжить оценку" if state["index"] else "Провести оценку"
    if state["index"] == len(rows):
        label = "Просмотреть итог"
    return {"inline_keyboard": [[dict(text=label, callback_data="review:"+key)]]}


def offer(module: str, since: int, owner: int, bot: int) -> dict:
    run = experiments.run_path(since)
    spec = json.loads(run.read_bytes())["spec"] if run.exists() else experiments.definition(module)
    if not spec:
        return {}
    pages = [p for p in (Path("workspace")/experiments.validate(spec)["root"]).glob("*/review.html")
             if p.stat().st_mtime_ns >= since]
    if len(pages) != 1:
        return {}
    return {"reply_markup": prepare(module, pages[0].parent.name, owner, bot, spec=spec)}
