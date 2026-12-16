"""Offline chart generated from local resource measurements."""

import argparse
import json
from html import escape
from pathlib import Path


def render(source: Path, *, interrupted: bool = False) -> Path:
    rows = [json.loads(line) for line in source.read_text(encoding="utf8").splitlines()]
    if not rows:
        raise ValueError("Нет замеров.")
    stages = list(dict.fromkeys(r["stage"] for r in rows))
    duration = max(1, rows[-1]["t"])
    parts = ["""<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI Highlights · Температура</title>
<style>
body{background:#0e151e;color:#eef5fc;font:16px/1.55 system-ui;margin:auto;padding:4%;max-width:1100px}
h1{font-size:clamp(24px,4vw,40px);margin:8px 0}strong{color:#77ebd1}b{color:#ffb56a}
#thermal-report>.panel{overflow:auto;margin:16px 0;border-radius:16px;background:#162332}
#chart{width:100%;height:auto;display:block;touch-action:pan-y;cursor:crosshair}
table{width:100%;border-collapse:collapse}
output{display:block;padding:12px 16px;background:#203346;font-variant-numeric:tabular-nums}
input{width:92%;margin:8px 4% 16px;accent-color:#77ebd1}
#cursor{pointer-events:none;stroke:white;stroke-width:1.2}
@media(max-width:720px){
body{padding:12px}h1{font-size:23px}output{font-size:14px}
table,tbody,tr,td{display:block}tr:first-child{display:none}
td:not(:first-child){display:flex;justify-content:space-between}
td:before{content:attr(data-label);color:#b8c8da}td{padding:6px 14px}
td:first-child{color:#77ebd1;font-weight:bold;background:#203346}
#chart text{font-size:30px}#chart .minor{display:none}
#chart polyline{stroke-width:4}#chart circle{r:4}
}
svg#chart text{fill:#c4d2e1}text{font-size:14px}td,th{padding:14px;text-align:right;border-bottom:1px solid #2c4052}
td:first-child,th:first-child{text-align:left}p,small{color:#b8c8da}circle:hover{r:5}
</style><body><main id="thermal-report"><strong>AI HIGHLIGHTS · ЩАДЯЩИЙ РЕЖИМ</strong>
<h1>Нагрев при обработке записи</h1>
""", "<p><b>Проверка прервана. Показаны только собранные замеры.</b></p>" if interrupted else "", """
<b>● CPU · 85 °C</b> &nbsp; <strong>● GPU · 75 °C</strong> &nbsp; пороги остановки
<div class="panel"><svg id="chart" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 424" role="img" aria-label="График температур по времени">"""]

    def x(row: dict) -> float:
        return 74 + 850 * row["t"] / duration

    def y(temp: float) -> float:
        return 360 - 3.4 * temp

    for temp in (0, 20, 40, 60, 80, 100):
        parts.append(f'<path d="M74 {y(temp)}h850" stroke="#354558"/>'
                     f'<text x="6" y="{y(temp)+7}">{temp}</text>')
    for i in range(7):
        t = round(duration*i/6)
        kind = "minor" if i % 2 else "major"
        parts.append(f'<text class="{kind}" text-anchor="middle" x="{74+850*i/6}" y="400">'
                     f'{t//60}:{t%60:02}</text>')
    for key, color, limit in (("cpu_c", "#ffb56a", 85), ("gpu_c", "#77ebd1", 75)):
        parts.append(f'<path d="M74 {y(limit)}h850" stroke="{color}" stroke-dasharray="5 6"/>')
    table = []
    labels = ["Замеров", "CPU макс., °C", "GPU макс., °C", "RAM мин., МиБ",
              "VRAM мин., МиБ", "Замеров в паузе"]
    for stage in stages:
        group = [r for r in rows if r["stage"] == stage]
        name = escape(stage)
        mid = (x(group[0])+x(group[-1]))/2
        mid = min(900, max(145, mid))
        parts.append(f'<text text-anchor="middle" x="{mid}" y="48">{name}</text>'
                     f'<path d="M{x(group[0])} 58V360" stroke="#668099"/>')
        for key, color in (("cpu_c", "#ffb56a"), ("gpu_c", "#77ebd1")):
            points = " ".join(f'{x(r):.1f},{y(r[key]):.1f}' for r in group)
            parts.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2"/>')
            for r in group:
                parts.append(f'<circle cx="{x(r)}" cy="{y(r[key])}" r="2.7" fill="{color}">'
                             f'<title>{name} · {r["t"]:.1f} с · CPU {int(r["cpu_c"])} °C · '
                             f'GPU {int(r["gpu_c"])} °C · нагрузка GPU {int(r["gpu_percent"])}%</title></circle>')
        values = [len(group), max(r["cpu_c"] for r in group), max(r["gpu_c"] for r in group),
                  min(r["ram_free_mib"] for r in group), min(r["vram_free_mib"] for r in group),
                  sum(r["state"] == "pause" for r in group)]
        table.append(f"<tr><td>{name}</td>" + "".join(
            f'<td data-label="{label}">{int(v)}</td>' for label, v in zip(labels, values)) + "</tr>")
    parts.append('<line id="cursor" y1="59" y2="360" visibility="hidden"/></svg>')
    parts.append(f'<output id="detail"></output><input id="sample" aria-label="Замер" '
                 f'type="range" min="0" max="{len(rows)-1}" value="0"></div>')
    samples = [[x(r), r["stage"], r["t"], r["cpu_c"], r["gpu_c"], r["gpu_percent"], r["state"]]
               for r in rows]
    parts.append("<script>const rows=" + json.dumps(samples).replace("<", "\\u003c") + ";")
    parts.append("""const chart=document.getElementById('chart'), slider=document.getElementById('sample');
const cursor=document.getElementById('cursor'), detail=document.getElementById('detail');
function show(i){
 const [x,stage,t,c,g,load,state]=rows[i];
 slider.value=i;
 cursor.setAttribute('x1',x);cursor.setAttribute('x2',x);cursor.setAttribute('visibility','visible');
 const mode={ready:'обычный режим',slow:'замедление',pause:'пауза'}[state]||state;
 detail.textContent=stage+' · '+t.toFixed(1)+' с · CPU '+c+' °C · GPU '+g+' °C · нагрузка GPU '+load+'% · '+mode;
}
function select(e){
 const pt=chart.createSVGPoint();pt.x=e.clientX;pt.y=e.clientY;
 const x=pt.matrixTransform(chart.getScreenCTM().inverse()).x;
 show(rows.reduce((best,r,i)=>Math.abs(r[0]-x)<Math.abs(rows[best][0]-x)?i:best,0));
}
slider.oninput=()=>show(Number(slider.value));
chart.onpointerdown=select;chart.onpointermove=select;
show(rows.reduce((best,r,i)=>r[3]>rows[best][3]?i:best,0));
</script><small>Время от запуска, мин:сек. Пунктир показывает пороги прерывания.
Коснись графика или перемести ползунок, чтобы посмотреть замер.</small>
<div class="panel"><table><tr><th>Модель</th>""")
    parts.append("".join(f"<th>{label}</th>" for label in labels) + "</tr>")
    parts.extend(table)
    parts.append("</table></div><p>Память — свободный остаток в МиБ. Между замерами возможны "
                 "краткие пики. На графике показано время до последнего замера.</p></main></body></html>")
    target = source.with_suffix(".html")
    with target.open("x", encoding="utf8") as stream:
        stream.write("".join(parts))
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("samples", type=Path)
    print(render(parser.parse_args().samples))
