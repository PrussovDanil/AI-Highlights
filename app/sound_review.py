"""Build a standalone listening page for a bounded selection of sound candidates."""

import base64
import io
import wave
from collections import Counter, defaultdict
from html import escape
from pathlib import Path

from app.audio import RATE

ROLES = {"microphone": "Микрофон", "discord": "Discord", "game": "Игра"}
CATEGORIES = {
    "laughter": "Смех", "shout": "Возглас", "gasp": "Резкий вдох", "groan": "Вздох или стон",
    "explosion": "Взрыв", "impact": "Удар", "glass": "Звон стекла",
    "footsteps": "Шаги", "alarm": "Сигнал тревоги", "beep": "Звуковой сигнал",
    "gunfire": "Выстрелы",
}


def _select(events: list[dict], windows: dict, per_category: int = 6) -> list[dict]:
    groups = defaultdict(list)
    for event in events:
        role, category = event["role"], event["category"]
        if role not in windows or role not in ROLES or category not in CATEGORIES:
            continue
        origin, audio = windows[role]
        if event["end"] <= origin or event["start"] >= origin + len(audio) / RATE:
            continue
        if len(audio) and event["start"] < event["end"]:
            groups[category, role].append(event)
    for group in groups.values():
        group.sort(key=lambda event: event["score"])
    # Give each category a turn. Prefer underrepresented roles within each round.
    categories, roles = Counter(), Counter()
    selected = []
    while groups and len(selected) < 36:
        category, role = min(
            groups, key=lambda key: (categories[key[0]], roles[key[1]], -groups[key][-1]["score"])
        )
        selected.append(groups[category, role].pop())
        categories[category] += 1
        roles[role] += 1
        if not groups[category, role]:
            del groups[category, role]
        if categories[category] == per_category:
            groups = {key: group for key, group in groups.items() if key[0] != category}
    return sorted(selected, key=lambda event: (event["category"], -event["score"]))


def _time(seconds: float) -> str:
    minutes, millis = divmod(round(abs(seconds) * 1000), 60000)
    hours, minutes = divmod(minutes, 60)
    sign = "−" if seconds < 0 else ""
    return f"{sign}{hours:02}:{minutes:02}:{millis // 1000:02}.{millis % 1000:03}"


def _card(event: dict, windows: dict) -> str:
    import numpy as np

    role = event["role"]
    origin, audio = windows[role]
    left = max(0, round((event["start"] - 1.5 - origin) * RATE))
    right = min(len(audio), round((event["end"] + 1.5 - origin) * RATE))
    if right - left > 10 * RATE:
        center = round((event["peak"] - origin) * RATE)
        left = max(left, min(center - 5 * RATE, right - 10 * RATE))
        right = left + 10 * RATE
    pcm = np.clip(np.rint(audio[left:right] * 32768), -32768, 32767).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        wav.writeframes(pcm.tobytes())
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    name = CATEGORIES[event["category"]]
    channel = f"A{int(event['obs'])} · {ROLES[role]}"
    peak = _time(event["peak"])
    return f"""<article class="{role}">
    <header><strong>{channel}</strong><span>Оценка {event['score']:.3f}</span></header>
    <h2>{name}</h2><small>{escape(event['label'])}</small>
    <p>Пик в исходнике <b>{peak}</b></p>
    <audio aria-label="{name}, {channel}, {peak}" controls preload="none"
        src="data:audio/wav;base64,{encoded}"></audio>
    <footer>{_time(origin + left / RATE)} — {_time(origin + right / RATE)}</footer>
    </article>"""


_PAGE = """<!doctype html>
<html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; media-src data:">
<title>AI Highlights · Проверка звука</title>
<style>
*{box-sizing:border-box}body{margin:auto;max-width:1180px;padding:4vh 4%;background:#10171e;
color:#f4f7fa;font:16px/1.5 system-ui,sans-serif;font-variant-numeric:tabular-nums}
h1{font-size:clamp(28px,5vw,44px);margin:6px 0}h2{margin:20px 0 0}
header{display:flex;justify-content:space-between;gap:6px;flex-wrap:wrap;font-size:14px}
span,small,footer,p{color:#b7c5d3}b{color:white}strong{color:#7ee6cc}
.discord strong{color:#bab7ff}.game strong{color:#ffc477}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,310px),1fr));
gap:16px;margin-top:24px}article{background:#1a2530;border:1px solid #344454;
border-radius:18px;padding:20px}audio{width:100%;display:block}footer{font-size:13px;margin-top:10px}
</style><body><strong>AI HIGHLIGHTS</strong><h1>Проверка звука</h1>
<p>Категории предложены моделью. Прослушайте фрагменты и проверьте, что слышно на каждой дорожке.
Время под плеером относится к исходной записи. Страница содержит локальные копии звука.</p>"""


def write_review(folder: Path, events: list[dict], windows: dict, *, laughter: bool = False) -> Path:
    """Embed WAV previews exclusively in a new local HTML file."""
    if laughter:
        events = [e for e in events if e["category"] == "laughter"]
    selected = _select(events, windows, 36 if laughter else 6)
    target = folder / ("laughter.html" if laughter else "review.html")
    with target.open("x", encoding="utf-8") as stream:
        stream.write(_PAGE)
        stream.write(f"<p>Фрагментов для проверки — {len(selected)} из {len(events)}</p><main>")
        for event in selected:
            stream.write(_card(event, windows))
        stream.write("</main></body></html>")
    return target
