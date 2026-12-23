"""Local comparison of completed passes. Never feeds results back to the models."""
from html import escape
import json
from pathlib import Path

from app import multipass
from app.verified import LIMIT

LABEL = {"game": "Игра", "speech": "Речь", "both": "Вместе", "unknown": "Неясно"}
ROLE = {"goal": "Цель", "action": "Действие", "outcome": "Исход", "missed": "Упущено"}
VARIANT = {"plain": "Без словаря", "hinted": "Со словарём", "linked": "После разбора"}
EDIT = {"review": "Посмотреть", "context": "Нужен контекст", "skip": "Пропустить"}


def checks(source: dict, own: dict, peer: dict, *, detailed: bool = False) -> list[str]:
    """Flag disagreements for human review. Agreement does not establish truth."""
    flags = []
    linked = own.get("linked", {})
    other = peer.get("hinted", {})
    required = multipass.STAGES + (("unfiltered", "audit") if detailed else ())
    if any(not own.get(stage) for stage in required):
        flags.append("Есть неполные ответы")
    limit = LIMIT if detailed else 110
    if any(isinstance(value, str) and len(value) == limit
           for answer in own.values() for value in answer.values()):
        flags.append(f"Возможно, объяснение обрезано на {limit} символах")
    if detailed and not own.get("audit"):
        flags.append("Проверка ролей недоступна. Объяснение получено без подсказок о ролях.")
    if linked.get("contrast", "").strip().casefold() in LABEL:
        flags.append("Вместо расхождения указана категория")
    if (linked.get("cause") == other.get("cause") and linked.get("cause") in LABEL
            and linked["cause"] != "unknown" and linked.get("ref") != other.get("ref")):
        flags.append("Категория совпала, но модели сослались на разные фразы")
    if not linked.get("cause") or linked["cause"] == "unknown":
        flags.append("Причина не установлена")
    elif other.get("cause") != linked["cause"]:
        flags.append("Другая модель без разбора не подтвердила категорию")
    roles = own.get("roles", {})
    if roles.get("missed", "0") != "0" and roles["missed"] in (
            roles.get("action"), roles.get("outcome"), roles.get("goal")):
        flags.append("Упущенная возможность совпала с другой ролью")
    if roles.get("goal", "0") != "0" and roles["goal"] == roles.get("outcome"):
        flags.append("Одна фраза для цели и исхода")
    for field in ("action", "outcome"):
        ref = roles.get(field, "0")
        if ref != "0":
            phrase = source["phrases"][ref][2]
            if len(phrase.split()) < 2 or "можно было" in phrase.casefold():
                flags.append("Проверить опору для поля «" + ROLE[field] + "»")
    edit = own.get("edit", {})
    if edit.get("decision") == "review":
        setup, end = edit["setup"], edit["reaction"]
        if "0" in (setup, end) or int(setup[1:]) > int(end[1:]):
            flags.append("Проверить порядок завязки и реакции")
    return flags


def render(folder: Path, scenes: dict, terms: dict, labels: dict | None = None,
           previews: dict | None = None, *, detailed: bool = False) -> str:
    html = ['''<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Разбор реплик</title><style>
body{font:16px/1.52 Segoe UI,sans-serif;background:#0e1822;color:#e7eff6;max-width:1120px;margin:auto;padding:22px}
article,details{background:#192a3a;border-radius:12px;padding:16px;margin:10px 0}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:12px}b,a,h2{color:#84e4ca}
small{color:#bbccde}aside{color:#ffc68a}video{width:100%;max-height:330px}
section{border-top:1px solid #415873;margin-top:25px}summary{cursor:pointer}
@media(max-width:700px){.pair{display:block}body{padding:10px}}</style>
<h1>Разбор реплик</h1><p>Только A1 и A2. Время относится к началу сегмента речи.
Сравнение с прямым ответом другой модели проверяет согласие по категории.
Решение о монтаже остаётся за автором.</p>''']
    html.append(" · ".join(f'<a href="#s{i}">{escape(key)}</a>' for i, key in enumerate(scenes)))
    for i, (key, lines) in enumerate(scenes.items()):
        source = multipass.evidence(lines, terms)
        phrases = source["phrases"]

        def cite(ref: str) -> str:
            if ref == "0":
                return "—"
            channel, at, text = phrases[ref]
            return f"<small>{escape(ref)} · {channel} · {at:+.2f} с</small> {escape(text)}"

        html.append(f'<section id="s{i}"><h2>{escape(key)}</h2>')
        if labels and key in labels:
            html.append("<p>Метка автора · " + LABEL[labels[key]] + "</p>")
        if previews and key in previews:
            html.append(f'<video controls preload="none" src="{escape(previews[key])}"></video>')
        hints = ", ".join(k + " — " + v for k, v in source["terms"].items())
        html.append("<p>Словарь · " + escape(hints or "совпадений нет") + "</p>")
        html.append("<details><summary>Реплики</summary>" +
                    "<br>".join(cite(ref) for ref in phrases) + "</details><div class=pair>")
        models = {}
        for size in "48":
            models[size] = {}
            for stage in multipass.STAGES + (("audit", "unfiltered") if detailed else ()):
                path = folder / f"{size}-{key}-{stage}.json"
                if path.exists():
                    models[size][stage] = json.loads(path.read_bytes()).get("answer", {})
        for size, peer in (("4", "8"), ("8", "4")):
            own = models[size]
            html.append(f"<article><b>Qwen3 {size}B</b>")
            variants = (dict(plain="Без словаря", hinted="Со словарём",
                             unfiltered="До проверки ролей", linked="После проверки ролей")
                        if detailed else VARIANT)
            for stage, title in variants.items():
                answer = own.get(stage)
                if answer:
                    html.append(f'<p>{title} · {LABEL[answer["cause"]]}<br>{escape(answer["why"])}'
                                f'<br>{cite(answer["ref"])}</p>')
                    if stage in ("linked", "unfiltered"):
                        html.append("<p>Расхождение · " + escape(answer["contrast"]) + "</p>")
            for field, ref in own.get("roles", {}).items():
                audit = own.get("audit", {})
                status = ""
                if field in audit.get("accepted", {}):
                    status = " · сохранено"
                elif field in audit.get("rejected", {}):
                    status = " · исключено"
                html.append(f"<div>{ROLE[field]} · {cite(ref)}{status}</div>")
            edit = own.get("edit")
            if edit:
                html.append(f'<p>Монтаж · {EDIT[edit["decision"]]}<br>{escape(edit["note"])}'
                            f'<br>{cite(edit["setup"])} → {cite(edit["reaction"])}</p>')
            for flag in checks(source, own, models[peer], detailed=detailed):
                html.append("<aside>" + escape(flag) + "</aside>")
            html.append("</article>")
        html.append("</div></section>")
    return "".join(html) + "</html>"
