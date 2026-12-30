"""Owner-only scoring of previously delivered Telegram videos."""
import json
import re
from pathlib import Path

from app import experiments, notify_menu
from app.notify_api import ApiError, Telegram
from app.recording_cache import atomic_json, signature
from app.review_offer import ACTIVE, clip, collection

SCORES = tuple(map(str, range(1, 11)))


def config(state: dict) -> dict:
    return state.get("spec") or experiments.DEFAULTS[state["module"]]


def choices(state: dict) -> dict[str, str]:
    return {str(i): label for i, label in enumerate(config(state).get("options", SCORES), 1)}


class Review:
    def __init__(self, api: Telegram, owner: int, bot: int, path: Path = ACTIVE):
        self.api, self.owner, self.bot, self.active = api, owner, bot, path
        self.path = path

    def load(self, key: str | None = None) -> dict | None:
        if key is None:
            if not self.active.exists():
                return None
            key = json.loads(self.active.read_bytes())
        if not re.fullmatch("[a-f0-9]{20}", key):
            return None
        self.path = self.active.with_name(f"review-{key}.json")
        if not self.path.exists():
            return None
        state = json.loads(self.path.read_bytes())
        if state["binding"] != signature([self.owner, self.bot]) or state["selection"] != key:
            return None
        return state

    def send(self, text: str, **extra) -> dict:
        return self.api.call("sendMessage", chat_id=self.owner, protect_content=True,
                             text=text, **extra)

    def show(self, state: dict) -> None:
        try:
            self._display(state)
        except (OSError, ValueError, ApiError) as exc:
            if isinstance(exc, ApiError) and exc.code not in (400, 413):
                raise
            state.update(pending=False, current=0)
            atomic_json(self.path, state)
            self.send("Ролик недоступен. Проверь файлы на ПК и нажми /review.")

    def _display(self, state: dict) -> None:
        i = state["index"]
        rows = state["answers"]
        total = len(rows)
        if i == total:
            rated = sum(r["answer"] is not None for r in rows)
            result = self.send(f"Готово! Оценено {rated} из {total}. Пропущено {total-rated}. "
                               "Ответы сохранены на ПК. Исправить оценку можно через /back.")
        else:
            row = rows[i]
            caption = (f"🎬 Фрагмент {i+1} из {total}\n"
                       "1–4 мимо · 5 резерв · 6–10 в монтаж\n"
                       "Нажми кнопку или отправь число.")
            options = choices(state)
            spec = config(state)
            if "options" in spec:
                caption = (f"🎬 Фрагмент {i+1} из {total} · {spec['title']}\n{spec['question']}\n"
                           + " · ".join(f"{k} — {v}" for k, v in options.items()))
            if row["answer"]:
                caption += f"\nТекущий ответ · {options[row['answer']]}"
            if row["note"]:
                caption += "\nКомментарий сохранён."

            def button(label: str, action: str) -> dict:
                return dict(text=label, callback_data="rate:"+action)

            keys = [[button(s, s) for s in part] for part in (SCORES[:5], SCORES[5:])]
            if "options" in spec:
                keys = [[button(label, key)] for key, label in options.items()]
            keys.append([button("💬 Комментарий", "note"), button("Пропустить →", "skip")])
            if i:
                keys.append([button("← Назад", "back")])
            source = state["messages"][i]
            markup = {"inline_keyboard": keys}
            if source:
                try:
                    result = self.api.call("copyMessage", chat_id=self.owner, from_chat_id=self.owner,
                                           message_id=source, caption=caption, protect_content=True,
                                           reply_markup=markup)
                except ApiError as exc:
                    if exc.code != 400:
                        raise
                    result = self.send(caption, reply_parameters={"message_id": source},
                                       reply_markup=markup)
            else:
                path = clip(collection(state["module"], state["selection"], spec), i)
                if path.stat().st_size != state["sizes"][i]:
                    raise ValueError("Changed preview")
                result = self.api.video(self.owner, path, caption, markup)
                state["messages"][i] = result["message_id"]
        state.pop("prompt", None)
        state.update(current=result["message_id"], pending=False, note=False)
        atomic_json(self.path, state)

    def resume(self) -> None:
        state = self.load()
        if state and state["pending"]:
            self.show(state)

    def menu(self, cmd: str, offset: int = 0) -> None:
        if cmd == "history":
            self.send(notify_menu.history(self.active.parent, self.owner, self.bot))
            return
        if cmd == "review":
            state = self.load()
            if state and state["index"] < len(state["answers"]):
                self.show(state)
                return
        self.send(**notify_menu.catalog(self.active.parent, self.owner, self.bot, offset))

    def handle(self, update: dict, private: bool) -> bool:
        query = update.get("callback_query")
        if query:
            data = query.get("data", "")
            if not data.startswith(("rate:", "review:", "queue:")):
                return False
            msg = query.get("message", {})
            chat = msg.get("chat", {})
            sender = query.get("from", {})
            if (sender.get("id") != self.owner or sender.get("is_bot") is not False
                    or chat.get("type") != "private" or chat.get("id") != self.owner):
                return True
            if data.startswith("queue:"):
                if re.fullmatch(r"queue:[0-9]{1,6}", data):
                    self.api.call("answerCallbackQuery", callback_query_id=query["id"])
                    self.menu("queue", int(data[6:]))
                return True
            if data.startswith("review:"):
                selected = self.load(data[7:])
                try:
                    self.api.call("answerCallbackQuery", callback_query_id=query["id"],
                                  text="Открываю" if selected else "Подборка недоступна")
                except ApiError:
                    pass
                if selected:
                    atomic_json(self.active, selected["selection"])
                    selected.update(pending=True, current=0)
                    atomic_json(self.path, selected)
                    self.show(selected)
                return True
            action = data[5:]
        else:
            msg = update.get("message", {})
            if not private:
                return False
            action = msg.get("text", "").strip()
            if not action:
                return False
        state = self.load()
        if not state:
            return False
        current, i = state["current"], state["index"]
        options = choices(state)
        total = len(state["answers"])
        if query:
            stale = (msg.get("message_id") != current or i == total or state["pending"]
                     or action not in (*options, "back", "note", "skip"))
            try:
                self.api.call("answerCallbackQuery", callback_query_id=query["id"],
                              text="Старая кнопка. Открой /review" if stale else "Принято")
            except ApiError:
                pass
            if stale:
                return True
        else:
            if action == "/review":
                self.show(state)
                return True
            if (not current or msg.get("message_id", 0) <= current or state["pending"]
                    or msg.get("reply_to_message", {}).get("message_id", current)
                    not in (current, state.get("prompt", current))):
                return False
            if action == "/back":
                action = "back"
            elif i == total:
                return False
            elif state["note"] and not action.startswith("/"):
                if len(action) > 600:
                    self.send("Сократи комментарий до 600 символов.")
                    return True
                state["answers"][i]["note"] = action
                state["note"] = False
                state.pop("prompt", None)
                atomic_json(self.path, state)
                self.send(f"Комментарий к №{i+1} сохранён. Теперь отправь оценку.")
                return True
            elif action not in options:
                if action.isdecimal():
                    self.send(f"Выбери кнопку или отправь число от 1 до {len(options)}.")
                    return True
                return False
        if action == "note":
            state["note"] = True
            atomic_json(self.path, state)
            prompt = self.send(f"Пришли комментарий к №{i+1} одним сообщением. Для отмены нажми /review.")
            state["prompt"] = prompt["message_id"]
            atomic_json(self.path, state)
            return True
        if action == "back":
            state["index"] = max(0, i-1)
        else:
            state["answers"][i]["answer"] = None if action == "skip" else action
            state["index"] = i+1
        state.update(pending=True, note=False)
        atomic_json(self.path, state)
        self.show(state)
        return True
