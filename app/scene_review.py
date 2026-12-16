"""Offline listening and manual review of the highest-ranked scene candidates."""

import base64
import io
import wave
from html import escape
from pathlib import Path

from app.laugh_context import priority_key
from app.audio import RATE

_ROLES = {"microphone": "Микрофон", "discord": "Discord", "game": "Игра"}
GAME_GAIN = 10 ** (-6 / 20)
_GAINS = {"microphone": (0.55, 0.28), "discord": (0.28, 0.55),
          "game": (0.16 * GAME_GAIN, 0.16 * GAME_GAIN)}


def preview_mix(tracks: list[dict]) -> str:
    """Attenuate game before equal-weight amix to preserve both voice levels."""
    inputs = {}
    for track in tracks:
        role, index = track["role"], track["index"]
        if role not in _GAINS:
            continue
        if type(index) is not int or index < 0 or role in inputs or index in inputs.values():
            raise ValueError("Проверьте индексы звуковых дорожек.")
        inputs[role] = index
    if inputs.keys() != _GAINS.keys():
        raise ValueError("Для превью нужны микрофон, Discord и игра.")
    return (f"[0:{inputs['game']}]volume={GAME_GAIN:.9f}[game];"
            f"[0:{inputs['microphone']}][0:{inputs['discord']}][game]"
            "amix=inputs=3:normalize=1[mix]")


def _clock(seconds: float) -> str:
    minutes, ms = divmod(round(abs(seconds) * 1000), 60000)
    hours, minutes = divmod(minutes, 60)
    sign = "−" if seconds < 0 else ""
    return f"{sign}{hours:02}:{minutes:02}:{ms // 1000:02}.{ms % 1000:03}"


def _mix(start: float, end: float, windows: dict) -> str:
    import numpy as np

    begin, stop = round(start * RATE), round(end * RATE)
    if begin >= stop:
        raise ValueError("Слишком короткий интервал сцены.")
    stereo = np.zeros((stop - begin, 2), dtype=np.float32)
    for role, gain in _GAINS.items():
        if role not in windows:
            continue
        origin, audio = windows[role]
        first = round(origin * RATE)
        left, right = max(begin, first), min(stop, first + len(audio))
        if right > left:
            signal = audio[left - first:right - first]
            stereo[left - begin:right - begin] += signal[:, None] * np.array(gain, np.float32)
    pcm = np.clip(np.rint(stereo * 32768), -32768, 32767).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as stream:
        stream.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
        stream.writeframes(pcm.tobytes())
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def _line(segment: dict, start: float) -> str:
    role = segment["role"]
    flag = '<em>проверить</em>' if segment.get("review") else ""
    position = max(0, segment["start"] - start)
    return f"""<li class="{role if role in _ROLES else 'other'}">
    <button class="seek" data-at="{position:.4f}" title="Слушать с этой реплики">
    {_clock(segment['start'])} · {_ROLES.get(role, 'Речь')}</button> {flag}
    <div>{escape(segment['text'])}</div></li>"""


def _rating(number: int) -> str:
    buttons = "".join(f'<button aria-pressed="false">{n}</button>' for n in range(1, 11))
    return (f'<h3>Оценка фрагмента · от 1 до 10</h3>'
            f'<div class="choices" role="group" aria-label="Оценка фрагмента {number}">{buttons}</div>'
            '<label>Комментарий<textarea rows="2" placeholder="Необязательно"></textarea></label>')


def _context_buttons(scene: dict) -> str:
    buttons = []
    for link in scene.get("laugh_context", []):
        if link["link"] == "unknown":
            continue
        label = "Ближайшая реплика" if link["link"] == "nearby" else "Возможная завязка"
        for t, title in [(link["setup"], label), (link["response"], "Ответ")]:
            if t is None or (title == "Ответ" and t == link["setup"]):
                continue
            offset = max(0, t - scene["start"] - .4)
            buttons.append(f'<button class="seek" data-at="{offset:.4f}">▶ {title} {_clock(t)}</button>')
    return "".join(buttons)


def _card(number: int, scene: dict, windows: dict) -> str:
    start, end, peak = scene["start"], scene["end"], scene["peak"]
    interval = f"{_clock(start)} — {_clock(end)}"
    lines = "".join(_line(s, start) for s in sorted(scene["segments"], key=lambda s: s["start"]))
    reasons = "".join(f'<span class="tag">{escape(s)}</span>' for s in scene["reasons"])
    doubts = "".join(f"<li>{escape(s)}</li>" for s in scene["doubts"])
    return f"""<article data-time="{interval}">
    <header><h2>Сцена {number:02d}</h2><span class="time">{interval}</span>
    <strong>Приоритет модели · {scene['score']:.1f} / 100</strong></header>
    <div class="columns"><section><div class="tags">{reasons}</div>
    <audio controls preload="none" aria-label="Сцена {number}"
        src="data:audio/wav;base64,{_mix(start, end, windows)}"></audio>
    {_context_buttons(scene)}
    <button class="seek" data-at="{max(0, peak - start - 1.5):.4f}"
        title="Слушать за полторы секунды до пика">▶ Пик {_clock(peak)}</button>
    {f'<h3>Что проверить</h3><ul>{doubts}</ul>' if doubts else ''}
    {_rating(number)}
    </section><section><h3>Реплики</h3>
    <ol>{lines or '<li>Реплик не распознано.</li>'}</ol></section></div></article>"""


_HEAD = """<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy"
 content="default-src 'none'; media-src 'self' data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>AI Highlights · Отбор сцен</title>
<style>
*{box-sizing:border-box}body{margin:auto;max-width:1080px;padding:30px 4%;background:#0d141c;
color:#eef4fb;font:16px/1.5 system-ui,sans-serif;font-variant-numeric:tabular-nums}
h1{font-size:clamp(32px,5vw,48px);margin:6px 0}h2{font-size:20px;margin:0}
h3,label{font-weight:600;font-size:14px;color:#bed0df;display:block;margin:0}
strong,a,.seek{color:#79ebce}p,.time,small{color:#b3c4d5}p{max-width:80ch}
nav,header,.tags,.choices{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
nav{background:#0d141c;padding:12px 0;position:sticky;top:0;z-index:1;justify-content:space-between}
progress{flex:1;max-width:42%;accent-color:#79ebce}article,#summary{background:#17222e;
margin:14px 0 26px;border:1px solid #324354;border-radius:18px;padding:22px;scroll-margin:80px}
article.done{border-color:#54b59f}header{border-bottom:1px solid #324354;padding-bottom:14px;
gap:10px 20px;margin-bottom:20px}header strong{margin-left:auto}
.columns{display:grid;grid-template-columns:1fr 1fr;gap:32px}section{min-width:0;overflow-wrap:anywhere}
audio,video{display:block;width:100%;margin:18px 0 16px}.tag,button{background:#26384a;
padding:7px 11px;border-radius:10px;font-size:14px}.tag{color:#c6dbed}
button{color:inherit;cursor:pointer;font-family:inherit;border:1px solid transparent}
button:hover{border-color:#79ebce}button[aria-pressed=true],#copy{color:#092a28;background:#79ebce}
.choices{display:grid;grid-template-columns:repeat(5,1fr);margin:10px 0 14px}
.choices button{min-height:46px;padding:4px;font-size:17px;font-weight:600}
.seek{padding:2px;background:none;font-weight:600;margin-bottom:8px;
color:#79ebce}.discord .seek{color:#c4b5ff}em,ul{color:#ffd28e;font-style:normal;font-size:14px}
ul{margin:6px 0;padding-left:18px}ol{padding:0 8px 0 0;list-style:none;max-height:380px;
overflow-y:auto}ol li{margin:0 0 12px}ol .seek{margin:0}
textarea{display:block;margin:7px 0 14px;resize:vertical;width:100%;background:#101923;
border:1px solid #415267;border-radius:10px;color:inherit;padding:10px;font:15px/1.5 system-ui}
::placeholder{color:#a2b6c8}#notice{margin-left:12px}
@media(max-width:760px){.columns{grid-template-columns:1fr;gap:12px}article{padding:15px}
progress{display:none}.time{order:3;width:100%;font-size:14px}}
</style></head><body>
<strong>AI HIGHLIGHTS</strong><h1>Отбор сцен</h1>
<p>Насколько хочется взять фрагмент в монтаж? 1 — мимо, 5 — есть потенциал, 10 — точно беру.
Повторное нажатие снимает оценку. Нажмите на время для перехода к моменту.</p>
<small>В странице есть фрагменты записи. В чат копируются только оценки, время и комментарии.
Скопируйте их до закрытия страницы.</small>
<nav><span id="count"></span><progress aria-label="Проверено"></progress>
<a href="#summary">К оценкам ↓</a></nav>"""

_TAIL = """<section id="summary"><h2>Оценки для чата</h2>
<textarea id="answer" aria-label="Текст оценок" rows="6" readonly></textarea>
<button id="copy">Скопировать оценки</button><span role="status" id="notice"></span></section>
<script>
const cards=[...document.querySelectorAll('article')], answer=document.querySelector('#answer');
const progress=document.querySelector('progress'), notice=document.querySelector('#notice');
function update(){
  let done=0;
  const rows=cards.map((card,i)=>{
    const pick=card.querySelector('[aria-pressed=true]');
    const note=card.querySelector('textarea').value.trim();
    card.classList.toggle('done',Boolean(pick));
    if(pick) done++;
    return (i+1)+'. '+card.dataset.time+' · '+(pick?pick.textContent+'/10':'Без оценки')+(note?' — '+note:'');
  });
  progress.max=cards.length||1;
  progress.value=done;
  document.querySelector('#count').textContent='Проверено '+done+' из '+cards.length;
  answer.value=rows.length?'Оценки сцен\\n'+rows.join('\\n'):'Нет сцен для проверки.';
  notice.textContent='';
}
cards.forEach(card=>{
  const audio=card.querySelector('audio,video');
  audio.onplay=()=>cards.forEach(c=>{if(c!==card)c.querySelector('audio,video').pause()});
  card.querySelectorAll('[data-at]').forEach(b=>b.onclick=()=>{
    audio.currentTime=Number(b.dataset.at);
    audio.play();
  });
  const choices=card.querySelectorAll('.choices button');
  choices.forEach(b=>b.onclick=()=>{
    const active=b.getAttribute('aria-pressed')==='true';
    choices.forEach(x=>x.setAttribute('aria-pressed',String(x===b&&!active)));
    update();
  });
  card.querySelector('textarea').oninput=update;
});
document.querySelector('#copy').onclick=async()=>{
  answer.focus();answer.select();
  let ok=false;
  try{await navigator.clipboard.writeText(answer.value);ok=true}
  catch{try{ok=document.execCommand('copy')}catch{}}
  notice.textContent=ok?'Скопировано':'Скопируйте выделенный текст вручную';
};
update();
</script></body></html>"""


def write_shortlist(folder: Path, groups: list[dict], windows: dict, *, video: bool = False) -> Path:
    """Play shared context once while keeping every approved cue accessible."""
    path = folder / ("review.html" if video else "shortlist.html")
    with path.open("x", encoding="utf-8") as stream:
        stream.write(_HEAD.replace("Отбор сцен", "Выбрано для монтажа"))
        for i, group in enumerate(groups, 1):
            start, end = group["start"], group["end"]
            interval = f"{_clock(start)} — {_clock(end)}"
            stream.write(f'<article data-time="{interval}"><h2>{i:02} · {interval}</h2>')
            if video:
                stream.write(f'<video playsinline controls preload="none" src="{i:02}.mp4"></video>')
            else:
                stream.write(f'<audio controls preload="none" src="data:audio/wav;base64,{_mix(start, end, windows)}"></audio>')
            stream.write(_rating(i))
            for pick in sorted(group["picks"], key=lambda p: p["peak"]):
                at = max(0, pick["peak"] - start - 3)
                source = "Видео" if pick["source"] == "user_video_review" else "Аудио"
                stream.write(f'<p><button data-at="{at}">{_clock(pick["peak"])} · '
                             f'{source} №{pick["rank"]}</button> {escape(pick["comment"] or "")}</p>')
            stream.write("</article>")
        stream.write(_TAIL.replace("Оценки сцен", "Оценки фрагментов"))
    return path


def write_review(folder: Path, scenes: list[dict], windows: dict, *, speech_only=False) -> Path:
    """Show ten overall picks or up to twenty additional speech candidates."""
    limit = 20 if speech_only else 10
    selected = sorted(scenes, key=priority_key)[:limit]
    path = folder / "review.html"
    with path.open("x", encoding="utf-8") as stream:
        heading = "Моменты по репликам" if speech_only else "Отбор сцен"
        stream.write(_HEAD.replace("Отбор сцен", heading))
        for number, scene in enumerate(selected, 1):
            stream.write(_card(number, scene, windows))
        stream.write(_TAIL.replace("Оценки сцен", "Оценки по репликам") if speech_only else _TAIL)
    return path
