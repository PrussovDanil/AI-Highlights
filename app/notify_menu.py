"""Owner-scoped review menu and locally recorded run history."""
import json
from pathlib import Path

from app import experiments
from app.notify_state import local_time
from app.recording_cache import signature


def entries(directory: Path, owner: int, bot: int) -> list[dict]:
    rows = []
    for path in directory.glob("review-*.json"):
        try:
            state = json.loads(path.read_bytes())
            if state["binding"] != signature([owner, bot]):
                continue
            key = state["selection"]
            spec = state.get("spec") or experiments.DEFAULTS[state["module"]]
            if path.name != f"review-{key}.json" or len(key) != 20:
                continue
            rows.append(dict(key=key, title=spec["title"], index=state["index"],
                             total=len(state["answers"]), stamp=path.stat().st_mtime))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(rows, key=lambda row: row["stamp"], reverse=True)


def catalog(directory: Path, owner: int, bot: int, offset: int = 0) -> dict:
    pending = [r for r in entries(directory, owner, bot) if r["index"] < r["total"]]
    if not pending:
        return dict(text="Все подборки оценены.")
    if offset >= len(pending):
        offset = 0
    keys = [[dict(text=f"{r['title'][:38]} · {r['index']}/{r['total']} · {r['key'][:4]}",
                  callback_data="review:"+r["key"])] for r in pending[offset:offset+8]]
    if len(pending) > 8:
        keys.append([dict(text="Ещё", callback_data=f"queue:{offset+8}")])
    return dict(text=f"Ожидают оценки · {len(pending)}", reply_markup={"inline_keyboard": keys})


def history(directory: Path, owner: int, bot: int) -> str:
    rows = []
    for path in sorted(experiments.RUNS.glob("*.json"), reverse=True)[:10]:
        try:
            data = json.loads(path.read_bytes())
            title = data["spec"]["title"]
            code = data.get("code")
            outcome = ("нет итога" if code is None else "готово" if code == 0
                       else "остановлено" if code in (130, -1073741510, 3221225786) else "ошибка")
            elapsed = f" · {data['seconds']} с" if "seconds" in data else ""
            rows.append(f"{local_time(data['started'])} · {title} · {outcome}{elapsed}")
        except (OSError, ValueError, TypeError, KeyError):
            continue
    reviews = entries(directory, owner, bot)[:10]
    if reviews:
        rows.append("Подборки · пройдено")
        rows.extend(f"{r['title']} · {r['index']}/{r['total']}" for r in reviews)
    return "История тестов\n" + ("\n".join(rows) or "Пока нет запусков.")
