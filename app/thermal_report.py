"""Offline chart generated from local resource measurements."""

import argparse
import json
from html import escape
from pathlib import Path


def render(source: Path) -> Path:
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
div{overflow:auto;margin:20px 0;border-radius:16px;background:#162332}
svg,table{width:100%;min-width:700px;display:table;border-collapse:collapse}
text{fill:#c4d2e1;font-size:14px}td,th{padding:14px;text-align:right;border-bottom:1px solid #2c4052}
td:first-child,th:first-child{text-align:left}p,small{color:#b8c8da}circle:hover{r:5}
</style><strong>AI HIGHLIGHTS · ЩАДЯЩИЙ РЕЖИМ</strong>
<h1>Нагрев при обработке записи</h1>
<b>● CPU</b> &nbsp; <strong>● GPU</strong> &nbsp; Температура в °C
<div><svg viewBox="0 0 1000 404" role="img" aria-label="График температур по времени">"""]

    def x(row: dict) -> float:
        return 54 + 914 * row["t"] / duration

    def y(temp: float) -> float:
        return 360 - 3.4 * temp

    for temp in (0, 20, 40, 60, 80, 100):
        parts.append(f'<path d="M54 {y(temp)}h914" stroke="#354558"/>'
                     f'<text x="12" y="{y(temp)+5}">{temp}</text>')
    for i in range(7):
        t = round(duration*i/6)
        parts.append(f'<text text-anchor="middle" x="{54+914*i/6}" y="386">'
                     f'{t//60}:{t%60:02}</text>')
    for key, color, limit in (("cpu_c", "#ffb56a", 85), ("gpu_c", "#77ebd1", 75)):
        parts.append(f'<path d="M54 {y(limit)}h914" stroke="{color}" stroke-dasharray="5 6"/>')
    table = []
    for stage in stages:
        group = [r for r in rows if r["stage"] == stage]
        name = escape(stage)
        mid = (x(group[0])+x(group[-1]))/2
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
        table.append(f"<tr><td>{name}</td>" + "".join(f"<td>{int(v)}</td>" for v in values) + "</tr>")
    parts.append("""</svg></div><small>Время от запуска, мин:сек. Пунктир показывает пороги
аварийного прерывания. Наведи курсор на точку для подробностей.</small>
<div><table><tr><th>Модель</th><th>Замеров</th><th>CPU макс.</th><th>GPU макс.</th>
<th>RAM мин.</th><th>VRAM мин.</th><th>Замеров в паузе</th></tr>""")
    parts.extend(table)
    parts.append("</table></div><p>Память — свободный остаток в МиБ. Между замерами возможны "
                 "краткие пики. На графике показано время до последнего замера.</p></html>")
    target = source.with_suffix(".html")
    with target.open("x", encoding="utf8") as stream:
        stream.write("".join(parts))
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("samples", type=Path)
    print(render(parser.parse_args().samples))
