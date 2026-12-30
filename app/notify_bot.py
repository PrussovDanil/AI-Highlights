"""Private outbound Telegram monitor with owner-confirmed test actions."""
import argparse
import hmac
import json
from pathlib import Path
import time

from app.night_runtime import exclusive
from app.notify_api import ApiError, Telegram
from app.notify_control import ACTIONS, Control, busy
from app.notify_key import protect
from app.notify_review import Review
from app.notify_state import local_time, render, snapshot, transition
from app import checked
from app.recording_cache import atomic_json

PRIVATE = Path("secrets")
OWNER = PRIVATE / "notify-owner.dpapi"
PAIR = PRIVATE / "notify-pair.json"
STATE = PRIVATE / "notify-state.json"
BUTTONS = {"Статус": "status", "Прогресс": "progress", "Температура": "temperature",
           "Память": "memory", "Проверить связь": "ping", "Помощь": "help"}
BUTTONS.update({label: action for action, label in ACTIONS.items()})
KEYBOARD = {"keyboard": [list(BUTTONS)[i:i+2] for i in range(0, len(BUTTONS), 2)],
            "resize_keyboard": True, "is_persistent": True}


def private_id(message: dict) -> int | None:
    chat, sender = message.get("chat", {}), message.get("from", {})
    uid = sender.get("id")
    if (chat.get("type") == "private" and type(uid) is int and uid > 0 and
            chat.get("id") == uid and sender.get("is_bot") is False and
            not any(k in message for k in ("sender_chat", "forward_origin", "via_bot", "business_connection_id"))):
        return uid
    return None


def command(message: dict, owner: int) -> str | None:
    if private_id(message) != owner:
        return None
    text = message.get("text", "").strip()
    if text in BUTTONS:
        return BUTTONS[text]
    if text.startswith("/") and text[1:] in (*BUTTONS.values(), "start"):
        return text[1:]
    return None


def bind(api: Telegram, suffix: str) -> None:
    """Explicit local action only. A Telegram message cannot replace the owner."""
    if OWNER.exists() or len(suffix) != 4 or not suffix.isdigit():
        raise ValueError("Binding not permitted")
    pair = json.loads(PAIR.read_bytes())
    updates = api.call("getUpdates", timeout=0)
    matches = set()
    for update in updates:
        message = update.get("message", {})
        uid = private_id(message)
        if uid and hmac.compare_digest(message.get("text", "").encode(), ("/start "+pair["code"]).encode()):
            matches.add(uid)
    if len(matches) != 1 or time.time() >= pair["expires"]:
        raise ValueError("Missing, ambiguous or expired pairing")
    uid = matches.pop()
    if not str(uid).endswith(suffix):
        raise ValueError("Unexpected account")
    identity = {"owner": uid, "bot": api.call("getMe")["id"],
                "offset": max(u["update_id"] for u in updates)+1}
    sealed = protect(json.dumps(identity).encode())
    with OWNER.open("xb") as out:
        out.write(sealed)
    PAIR.unlink()


def send(api: Telegram, owner: int, text: str) -> None:
    api.call("sendMessage", chat_id=owner, text=text, protect_content=True, reply_markup=KEYBOARD)


def launch_line() -> str:
    if not checked.LAUNCH.exists():
        from app.review_offer import ROOTS
        try:
            plans = ((p.stat().st_mtime, module) for module, root in ROOTS.items()
                     for p in (Path("workspace")/root).glob("*/plan.json"))
            stamp, module = max(plans)
            return (f"Последний запуск · {checked.LABELS[module]}\n"
                    f"По времени записи плана · {local_time(stamp)} (время ПК)\n\n")
        except (OSError, ValueError, KeyError):
            return ""
    try:
        data = json.loads(checked.LAUNCH.read_bytes())
        label = checked.LABELS[data["module"]]
        stamp = local_time(data["started"])
        if stamp:
            return f"Последний запуск · {label}\n{stamp} (время ПК)\n\n"
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return ""


def reply(cmd: str, folder: Path) -> str:
    if cmd == "ping":
        return "Связь с ноутбуком есть. Уведомления включены."
    if cmd in ("help", "start"):
        return ("AI Highlights · Личный чат\n" +
                "\n".join(f"/{v} — {k}" for k, v in BUTTONS.items()) +
                "\n\nДля остановки и продолжения нужно подтверждение. "
                "Ожидание памяти — 10 мин, охлаждение — 5 мин, "
                "нет прогресса — 15 мин. Остановка и завершение — сразу.")
    header = launch_line() if cmd == "status" else ""
    try:
        now = time.time()
        text = render(current(folder, now), now, cmd)
        return header + ("Отдельный мониторинг\n" if header else "") + text
    except (OSError, ValueError, KeyError, TypeError):
        return header + "Нет данных от обработки. Уведомления включены."


def current(folder: Path, now: float) -> dict:
    data = snapshot(folder, now)
    if data["mode"] == "manual" and busy():
        data["mode"] = "stopping"
    return data


def handle(api: Telegram, control: Control, update: dict) -> None:
    owner = control.owner
    if "callback_query" in update:
        query = update["callback_query"]
        text = control.confirm(query)
        if text is None:
            return
        try:
            api.call("answerCallbackQuery", callback_query_id=query["id"])
            api.call("editMessageReplyMarkup", chat_id=owner,
                     message_id=query["message"]["message_id"], reply_markup={"inline_keyboard": []})
        except ApiError:
            pass
    else:
        message = update.get("message", {})
        cmd = command(message, owner)
        if not cmd:
            return
        text = (control.request(api, cmd, message.get("date", 0)) if cmd in ACTIONS
                else reply(cmd, control.folder))
    if text:
        send(api, owner, text)


def run(folder: Path) -> None:
    identity = json.loads(protect(OWNER.read_bytes(), decrypt=True))
    api = Telegram()
    owner = identity["owner"]
    control = Control(folder, owner)
    review = Review(api, owner, identity["bot"])
    status = json.loads(STATE.read_bytes()) if STATE.exists() else {}
    offset = max(status.get("offset", 0), identity["offset"])
    if status.get("folder") != folder.name:
        status = {"folder": folder.name, "offset": offset}
    connected = False
    while True:
        try:
            if not connected:
                if api.call("getMe")["id"] != identity["bot"] or api.call("getWebhookInfo")["url"]:
                    raise RuntimeError("Bot identity or delivery mode changed")
                api.call("setMyCommands", scope={"type": "chat", "chat_id": owner},
                         commands=[{"command": v, "description": k} for k, v in BUTTONS.items()])
                if status.get("keyboard") != 2:
                    send(api, owner, "Личный чат подключён.\n"+reply("help", folder))
                    status["welcome"] = True
                    status["keyboard"] = 2
                    atomic_json(STATE, status)
                connected = True
                print("Connected", flush=True)
            review.resume()
            now = time.time()
            try:
                view = current(folder, now)
            except (OSError, KeyError, ValueError, TypeError):
                view = None
            if control.failure():
                send(api, owner, "Продолжение не запустилось. Проверь журнал на ноутбуке.")
            if view and view["mode"] != "stopping":
                alert, next_state = transition(view, status.get("alerts", {}), now)
                if alert:
                    send(api, owner, render(view, now, event=alert))
                    print("Alert", alert, flush=True)
                if next_state != status.get("alerts"):
                    status["alerts"] = next_state
                    atomic_json(STATE, status)
            updates = api.call("getUpdates", timeout=8, offset=offset, allowed_updates=["message", "callback_query"])
            for update in updates:
                if update["update_id"] < offset:
                    continue
                # Persist before side effects so a reconnect cannot repeat an action.
                offset = update["update_id"] + 1
                status["offset"] = offset
                atomic_json(STATE, status)
                msg = update.get("message", {})
                if command(msg, owner) or not review.handle(update, private_id(msg) == owner):
                    handle(api, control, update)
        except ApiError as exc:
            print("Delivery error", exc.code, flush=True)
            if exc.code in (401, 403, 409):
                return
            time.sleep(max(5, exc.delay))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--bind")
    args = parser.parse_args()
    if not args.folder.resolve().is_relative_to(Path("workspace").resolve()) or not args.folder.is_dir():
        raise ValueError("Invalid review folder")
    with exclusive(PRIVATE):
        if args.bind:
            bind(Telegram(), args.bind)
        run(args.folder)


if __name__ == "__main__":
    main()
