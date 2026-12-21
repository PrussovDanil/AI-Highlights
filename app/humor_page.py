"""Standalone video review for a subset of an original numbered selection."""
import hashlib
import json
from html import escape
from pathlib import Path

from app.humor_feedback import CONTEXT, HEADER, TYPES
from app.scene_review import _HEAD, _clock

STYLE = """
body{max-width:900px}video{aspect-ratio:16/9;background:#080d12;border-radius:12px}
.tags{margin:10px 0}.tags button{min-height:41px}.hint{font-size:14px;min-height:22px}
summary{cursor:pointer;color:#79ebce}details{margin-bottom:18px}dt{font-weight:bold}
dd{margin:0 0 9px;color:#bed0df}#save{font-size:13px}label{margin-top:14px}
@media(min-width:680px){.choices{grid-template-columns:repeat(10,1fr)}}
@media(max-width:520px){body{padding:10px}article{padding:12px}nav{font-size:14px}}
"""
SCRIPT = r"""
const cards=[...document.querySelectorAll('article')], answer=document.querySelector('#answer');
const notice=document.querySelector('#notice'), statusLine=document.querySelector('#save');
function chosen(card,k){
 return [...card.querySelectorAll('[data-key="'+k+'"] [aria-pressed=true]')].map(b=>b.textContent);
}
function update(){
 const rows=[], state={};
 for(const c of cards){
  const id=c.dataset.id, h=chosen(c,'humor'), m=chosen(c,'edit'), t=chosen(c,'types'), k=chosen(c,'context');
  const note=c.querySelector('textarea').value;
  state[id]={humor:h,edit:m,types:t,context:k,note};
  const active=h.length||m.length||t.length||k.length||note.trim();
  c.querySelector('.tier').textContent=!m.length?'':m[0]==='5'?'Творческий резерв':
    Number(m[0])>=6?'Основная подборка':'Пропустить';
  c.classList.toggle('done',Boolean(active));
  c.querySelector('.hint').textContent=t.map(x=>x+' — '+definitions[x]).join(' ');
  if(!active)continue;
  rows.push(id+'. '+c.dataset.time+' · юмор '+(h[0]||'–')+' · монтаж '+(m[0]||'–')+
   ' · тип '+(t.join(', ')||'–')+' · контекст '+(k[0]||'–')+
   (note.trim()?' — '+note.trim().replace(/\s+/gu,' '):''));
 }
 answer.value=rows.length?heading+'\n'+rows.join('\n'):'';
 document.querySelector('#count').textContent='С пометками '+rows.length+' из '+cards.length;
 document.querySelector('#copy').disabled=!rows.length;
 notice.textContent='';
 try{localStorage.setItem(key,JSON.stringify(state));statusLine.textContent='Черновик в этом браузере. Для импорта скопируй оценки в чат.'}
 catch{statusLine.textContent='Автосохранение недоступно. Скопируй оценки перед закрытием.'}
}
let state={};
try{state=JSON.parse(localStorage.getItem(key)||'{}')||{}}catch{}
for(const c of cards){
 const draft=state[c.dataset.id]||{}, field=c.querySelector('textarea');
 field.value=draft.note||'';field.oninput=update;
 c.querySelector('video').onplay=()=>cards.forEach(other=>{if(other!==c)other.querySelector('video').pause()});
 for(const g of c.querySelectorAll('[data-key]')){
  const group=g.dataset.key;
  for(const b of g.querySelectorAll('button')){
   b.setAttribute('aria-pressed',String((draft[group]||[]).includes(b.textContent)));
   b.onclick=()=>{
    const was=b.getAttribute('aria-pressed')==='true';
    for(const x of g.querySelectorAll('button')){
     if(group!=='types'||b.textContent==='Без шутки'||x.textContent==='Без шутки')
      x.setAttribute('aria-pressed','false');
    }
    b.setAttribute('aria-pressed',String(!was));update();
   };
  }
 }
}
document.querySelector('#copy').onclick=async()=>{
 answer.focus();answer.select();
 try{await navigator.clipboard.writeText(answer.value);notice.textContent='Скопировано'}
 catch{notice.textContent='Скопируй выделенный текст вручную'}
};
update();
"""


def _buttons(key: str, title: str, values: list[str]) -> str:
    css = "choices" if key in ("humor", "edit") else "tags"
    buttons = "".join(f'<button type="button">{escape(x)}</button>' for x in values)
    return (f'<h3>{title}</h3><div class="{css}" data-key="{key}" role="group" '
            f'aria-label="{title}">{buttons}</div>')


PAGE_SIZE = 20


def write_pages(selection: Path, ids: list[int], target: Path) -> list[Path]:
    """Paginate an already ordered selection, retaining original rating IDs."""
    groups = json.loads(selection.read_bytes())
    if (not isinstance(ids, list) or not ids
            or any(type(i) is not int or not 1 <= i <= len(groups) for i in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("Invalid positions")
    pages = [target if not i else target.with_name(f"{target.stem}-{i//PAGE_SIZE+1:02}.html")
             for i in range(0, len(ids), PAGE_SIZE)]
    if any(p.exists() for p in pages):
        raise FileExistsError("Review page exists")
    for i in ids:
        video = selection.parent / f"{i:02}.mp4"
        if not video.is_file():
            raise FileNotFoundError(video)
    for j, page in enumerate(pages):
        write_page(selection, ids[j*PAGE_SIZE:(j+1)*PAGE_SIZE], page)
    return pages


def write_page(selection: Path, ids: list[int], target: Path) -> None:
    """Videos are siblings of selection. Keep the same IDs for ratings.save."""
    raw = selection.read_bytes()
    groups = json.loads(raw)
    if (not 1 <= len(ids) <= PAGE_SIZE or len(set(ids)) != len(ids)
            or any(type(i) is not int or not 1 <= i <= len(groups) for i in ids)):
        raise ValueError("Invalid selection")
    pages = [_HEAD.split("<strong>AI HIGHLIGHTS")[0].replace("</style>", STYLE+"</style>"),
             """<strong>AI HIGHLIGHTS</strong><h1>Юмор и монтаж</h1>
<p>Можно заполнить только то, что важно. Повторное нажатие снимает выбор.
Один момент может сочетать несколько типов юмора.</p>
<details><summary>Чем отличаются типы юмора?</summary><dl>""",
             "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in TYPES.items()),
             """</dl></details><small id="save"></small>
<nav><span id="count"></span><a href="#summary">К оценкам ↓</a></nav>"""]
    scale = list(map(str, range(1, 11)))
    for i in ids:
        video = selection.parent / f"{i:02}.mp4"
        if not video.is_file():
            raise FileNotFoundError(video)
        src = video.resolve().relative_to(target.resolve().parent.parent).as_posix()
        group = groups[i-1]
        stamp = _clock(group["start"]) + " — " + _clock(group["end"])
        pages.extend([f'<article data-id="{i}" data-time="{stamp}"><header><h2>Момент № {i}</h2>'
                      f'<span class="time">{stamp}</span></header>'
                      f'<video controls playsinline preload="none" src="../{escape(src)}"></video>',
                      _buttons("humor", "Насколько смешно? 1 — совсем нет, 10 — до слёз", scale),
                      _buttons("edit", "Монтаж · 1–4 — пропустить, 5 — творческий резерв, 6–10 — основная подборка", scale),
                      '<strong class="tier" aria-live="polite"></strong>',
                      _buttons("types", "Что здесь смешного?", list(TYPES)),
                      '<p class="hint" aria-live="polite"></p>',
                      _buttons("context", "Хватает ли контекста?", list(CONTEXT)),
                      '<label>Пояснение<textarea rows="2" placeholder="Например, это отсылка к прошлому раунду"></textarea></label></article>'])
    key = hashlib.sha256(raw + str(ids).encode()).hexdigest()
    pages.extend(['<section id="summary"><h2>Оценки для чата</h2>'
                  '<textarea id="answer" aria-label="Оценки" readonly rows="6"></textarea>'
                  '<button id="copy">Скопировать оценки</button><span id="notice" role="status"></span>'
                  '</section><script>', f'const key="humor-{key}",heading={json.dumps(HEADER)},'
                  f'definitions={json.dumps(TYPES)};', SCRIPT, '</script></body></html>'])
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("".join(pages), encoding="utf8")


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Собрать подборку с двумя шкалами")
    parser.add_argument("selection", type=Path)
    parser.add_argument("mapping", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        ids = json.loads(args.mapping.read_bytes())["positions"]
        if args.output.exists() or args.output.suffix.lower() != ".html":
            parser.error("Укажите новый файл HTML.")
        for page in write_pages(args.selection, ids, args.output):
            print(page)
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        parser.error("Проверьте подборку, номера, видео и путь к странице.")


if __name__ == "__main__":
    main()
