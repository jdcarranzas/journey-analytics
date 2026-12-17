"""Del JSON `ja-report/1` al HTML (spec 07 §4.1): una página autocontenida, sin fuentes ni scripts externos.

Anatomía: encabezado → KPIs → "What we see" → tarjetas → pie. Gráficos en SVG inline (D3) con `<title>` y una tabla
equivalente para lectores de pantalla. El HTML lleva su JSON embebido (`application/json`, no se ejecuta):
`rebuild_check` vuelve a renderizar cada página solo desde ese JSON y exige el mismo HTML byte por byte.
"""

from __future__ import annotations

import re
from html import escape
from pathlib import Path
from typing import Any

from ja.reports.model import Element, Report, load_report
from ja.reports.style import CSS

DESCRIPTIVE = "Descriptive only"
TONES = {"bad", "warn", "mute", "ok"}
_EMBED = re.compile(r'<script type="application/json" id="ja-report">(.*?)</script>', re.S)
W, H, PAD, LEFT = 640, 200, 28, 52


def _t(value: Any) -> str:
    return escape(str(value), quote=True)


def _tag(label: str | None, tone: str | None) -> str:
    if not label:
        return ""
    return f'<span class="tag {tone if tone in TONES else "mute"}">{_t(label)}</span>'


def _chart(data: dict[str, Any], title: str) -> str:
    """`x`: etiquetas; `series`: [{name, values}]; `marks`: etiquetas de `x` a resaltar (p. ej. días inusuales)."""
    x: list[Any] = data["x"]
    series: list[dict[str, Any]] = data["series"]
    numbers = [v for s in series for v in s["values"] if v is not None]
    top = max(numbers, default=1) or 1
    step = (W - PAD - LEFT) / max(len(x) - 1, 1)

    def xy(i: int, v: float) -> tuple[str, str]:
        return f"{LEFT + i * step:.1f}", f"{H - PAD - (H - 2 * PAD) * v / top:.1f}"

    lines: list[str] = []
    for k, s in enumerate(series):
        run: list[str] = []
        for i, v in enumerate([*s["values"], None]):
            if v is None:
                if run:
                    lines.append(f'<polyline class="s{min(k, 1)}" fill="none" points="{" ".join(run)}"/>')
                run = []
            else:
                run.append(",".join(xy(i, v)))
    marked = set(data.get("marks", []))
    marks = [
        '<circle class="mark" r="4" cx="{}" cy="{}"/>'.format(*xy(i, series[0]["values"][i] or 0))
        for i, label in enumerate(x)
        if label in marked
    ]
    axis = f'<line class="axis" x1="{LEFT}" y1="{H - PAD}" x2="{W - PAD}" y2="{H - PAD}"/>'
    axis += f'<line class="axis" x1="{LEFT}" y1="{PAD}" x2="{LEFT}" y2="{H - PAD}"/>'
    axis += f'<text x="{LEFT - 6}" y="{PAD + 4}" text-anchor="end">{top:,.0f}</text>'
    axis += f'<text x="{LEFT - 6}" y="{H - PAD + 4}" text-anchor="end">0</text>'
    ends = f'<text x="{LEFT}" y="{H - 8}">{_t(x[0])}</text>' if x else ""
    ends += f'<text x="{W - PAD}" y="{H - 8}" text-anchor="end">{_t(x[-1])}</text>' if x else ""
    svg = (
        f'<svg viewBox="0 0 {W} {H}" role="img" aria-hidden="true"><title>{_t(title)}</title>{axis}'
        f"{''.join(lines)}{''.join(marks)}{ends}"
        f'<text x="{PAD}" y="14">{_t(data.get("top_label", ""))}</text></svg>'
    )
    head = "".join(f'<th class="n">{_t(s["name"])}</th>' for s in series)
    rows = "".join(
        f"<tr><td>{_t(label)}</td>"
        + "".join(f'<td class="n">{_t(s["displays"][i] if "displays" in s else s["values"][i])}</td>' for s in series)
        + "</tr>"
        for i, label in enumerate(x)
    )
    legend = "".join(f'<span class="key s{min(k, 1)}"></span>{_t(s["name"])}' for k, s in enumerate(series))
    head = f"<tr><th>{_t(data.get('x_name', ''))}</th>{head}</tr>"
    table = f'<table class="sr-only"><caption>{_t(title)}</caption>{head}{rows}</table>'
    return f'{svg}<p class="sub legend">{legend}</p>{table}'


def _bars(data: dict[str, Any]) -> str:
    rows: list[dict[str, Any]] = data["rows"]
    top = max((abs(r["value"]) for r in rows if r["value"] is not None), default=1) or 1
    out: list[str] = []
    for r in rows:
        width = 0 if r["value"] is None else round(100 * abs(r["value"]) / top, 1)
        out.append(
            f'<div class="bar"><span>{_t(r["label"])}{_tag(r.get("tag"), r.get("tone"))}</span>'
            f'<span class="track"><span class="fill" style="display:block;width:{width}%"></span></span>'
            f'<span class="n">{_t(r["display"])}</span></div>'
        )
    return "".join(out)


def _pairs(data: dict[str, Any]) -> str:
    names: list[str] = data["names"]
    head = "".join(f'<th class="n">{_t(n)}</th>' for n in names)
    rows = "".join(
        f"<tr><td>{_t(r['label'])}{_tag(r.get('tag'), r.get('tone'))}</td>"
        + "".join(f'<td class="n">{_cell(d)}</td>' for d in r["displays"])
        + "</tr>"
        for r in data["rows"]
    )
    return f"<table><tr><th>{_t(data.get('label', ''))}</th>{head}</tr>{rows}</table>"


def _cell(display: str) -> str:
    """Un valor con su intervalo ("10.0% · 95% CI 8.5–11.7%"): el intervalo va en una segunda línea chica."""
    value, sep, ci = display.partition(" · 95% CI")
    return _t(value) + (f'<span class="ci">95% CI{_t(ci)}</span>' if sep else "")


def _health(data: dict[str, Any]) -> str:
    tone = {"ok": "ok", "warn": "warn", "fail": "bad"}
    items = "".join(
        f"<li>{_t(r['label'])}{_tag(r['status'], tone.get(r['status']))} <span class='n'>{_t(r['display'])}</span></li>"
        for r in data.get("rows", [])
    )
    head = f'<p><strong class="{tone.get(data["status"], "mute")}">{_t(data["headline"])}</strong></p>'
    return head + (f"<ul>{items}</ul>" if items else "")


def _table(data: dict[str, Any]) -> str:
    """Tabla de datos: las celdas numéricas (la mayoría) sin clase, a la derecha; solo las de texto llevan `t`."""
    numeric: list[bool] = data.get("numeric", [False] * len(data["columns"]))
    low: list[bool] = data.get("low", [False] * len(data["rows"]))
    tags = ["<td>" if n else '<td class="t">' for n in numeric]
    head = "".join(
        f"<th{'' if n else ' class="t"'}>{_t(c)}</th>" for c, n in zip(data["columns"], numeric, strict=True)
    )
    rows = "".join(
        f"<tr{' class="low"' if lo else ''}>" + "".join(f"{t}{_t(c)}</td>" for t, c in zip(tags, row, strict=True))
        for row, lo in zip(data["rows"], low, strict=True)
    )
    note = '<p class="tag-desc">Muted rows: low confidence (small volume).</p>' if any(low) else ""
    return f'<table class="grid"><tr>{head}</tr>{rows}</table>{note}'


def _element(element: Element, title: str) -> str:
    data = element.data
    if element.type == "chart":
        return _chart(data, title)
    if element.type == "bars":
        return _bars(data)
    if element.type == "pairs":
        return _pairs(data)
    if element.type == "health":
        return _health(data)
    if element.type == "table":
        return _table(data)
    css = "sub" if element.type == "note" else ""
    return f'<p class="{css}">{_t(data["text"])}</p>'


def render(report: Report) -> str:
    h = report.header
    context = "".join(f"<li>{_t(c)}</li>" for c in h.context)
    kpis = "".join(
        f'<div class="kpi"><div class="label">{_t(k.label)}</div><div class="value">{_t(k.display)}</div>'
        f'<div class="sub">{_t(k.sub)}</div></div>'
        for k in report.kpis
    )
    see = "".join(f"<li>{_t(s.text)}</li>" for s in report.see)
    blocks = "".join(
        f'<div class="block {b.layout}">'
        + "".join(
            f'<section class="card"><h3>{_t(c.title)}</h3>'
            + (f'<p class="sub">{_t(c.subtitle)}</p>' if c.subtitle else "")
            + "".join(_element(e, c.title) for e in c.elements)
            + "</section>"
            for c in b.cards
        )
        + "</div>"
        for b in report.blocks
    )
    embedded = report.to_json().replace("</", "<\\/")
    title = f"{h.journey_id} · {h.stage}" + (" · full report" if h.page == "full" else "")
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{_t(title)}</title><style>{CSS}</style></head><body><main>"
        f'<header><p class="muted">{_t(title)} · updated {_t(h.updated)}</p><h1>{_t(h.question)}</h1>'
        f'<ul class="ctx">{context}</ul></header>'
        + (f'<section class="kpis">{kpis}</section>' if kpis else "")
        + (
            f'<section class="see"><h2>What we see</h2><span class="tag-desc">{DESCRIPTIVE}</span>'
            f"<ol>{see}</ol></section>"
            if see
            else ""
        )
        + blocks
        + f"<footer>{_t(report.foot)}</footer></main>"
        f'<script type="application/json" id="ja-report">{embedded}</script></body></html>\n'
    )


def embedded_report(page: str) -> Report:
    match = _EMBED.search(page)
    if match is None:
        raise ValueError("la página no trae su JSON embebido (script application/json id=ja-report)")
    return load_report(match.group(1))  # el escape "<\\/" es JSON válido: se lee como "</"


def rebuild_check(directory: str | Path) -> list[tuple[str, bool, str]]:
    """Por cada `*.html` de `directory`: (archivo, ok, detalle). ok = renderizar su JSON da el mismo HTML."""
    out: list[tuple[str, bool, str]] = []
    for path in sorted(Path(directory).glob("*.html")):
        page = path.read_text(encoding="utf-8")
        try:
            rebuilt = render(embedded_report(page))
        except ValueError as exc:
            out.append((path.name, False, str(exc).splitlines()[0]))
            continue
        same = rebuilt == page
        out.append((path.name, same, "idéntico" if same else "el HTML no sale de su JSON"))
    return out
