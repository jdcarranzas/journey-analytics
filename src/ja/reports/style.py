"""Tokens de estilo de los reportes (D2 y D10 de la tanda 06): colores y tipografía en un solo lugar.

Modo oscuro de base; `@media print` en claro. Las fuentes se nombran sin descargarlas: si no están instaladas, cae al
respaldo del sistema. Sobre `surface` solo va texto `ink`: `muted` sobre `surface` no llega a 4.5:1 (4.47), así que las
tarjetas van sobre `bg` y `surface` se usa para rellenos (barras, fondos de KPI con texto `ink`).
"""

from __future__ import annotations

DARK = {
    "bg": "#141414",
    "ink": "#ECE9E3",
    "muted": "#A3A69C",
    "surface": "#3B3B46",
    "accent": "#8B88FF",
    "line": "#2E2E2C",
    # semánticos de lectura (D10): la etiqueta siempre va también en texto
    "bad": "#FF8A80",
    "warn": "#F2C94C",
    "mute": "#B8BAB2",
}
PRINT = {
    "bg": "#FFFFFF",
    "ink": "#141414",
    "muted": "#55584F",
    "surface": "#E4E4EA",
    "accent": "#4B47C9",
    "line": "#D0D0CC",
    "bad": "#B3261E",
    "warn": "#8A5A00",
    "mute": "#55584F",
}
FONTS = {
    "title": "Newsreader, Georgia, serif",
    "text": "Inter, system-ui, sans-serif",
    "data": '"JetBrains Mono", ui-monospace, monospace',
}
TEXT_TOKENS = ("ink", "muted", "accent", "bad", "warn", "mute")  # colores de texto normal sobre `bg`
ON_SURFACE = ("ink",)  # colores de texto sobre `surface`


def _vars(tokens: dict[str, str]) -> str:
    return "".join(f"--{k}:{v};" for k, v in tokens.items())


CSS = f"""
:root{{{_vars(DARK)}--f-title:{FONTS["title"]};--f-text:{FONTS["text"]};--f-data:{FONTS["data"]}}}
@media print{{:root{{{_vars(PRINT)}}}}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 var(--f-text)}}
main{{max-width:960px;margin:0 auto;padding:32px 20px}}
h1,h2,h3{{font-family:var(--f-title);font-weight:500;margin:0 0 8px}}
h1{{font-size:30px}} h2{{font-size:22px;margin-top:32px}} h3{{font-size:18px}}
.ctx,.sub,.foot,.muted{{color:var(--muted)}}
.ctx{{list-style:none;padding:0;margin:4px 0 0;display:flex;flex-wrap:wrap;gap:4px 20px;font-size:13px}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:24px 0}}
.kpi{{background:var(--surface);border-radius:8px;padding:14px 16px}}
.kpi .label{{font-size:13px}}
.kpi .value{{font:600 28px/1.2 var(--f-data)}} .kpi .sub{{color:var(--ink);font-size:13px}}
.see ol{{margin:8px 0 0;padding-left:22px}} .tag-desc{{font:12px var(--f-data);color:var(--muted)}}
.block{{display:grid;gap:16px;margin-top:16px}} .block.pair{{grid-template-columns:repeat(auto-fit,minmax(320px,1fr))}}
.card{{border:1px solid var(--line);border-radius:8px;padding:16px;overflow-x:auto;container-type:inline-size}}
.card .sub{{font-size:13px;margin-bottom:8px}}
table{{border-collapse:collapse;width:100%;font-size:13px}}
th,td{{text-align:left;padding:4px 8px;border-bottom:1px solid var(--line)}}
td.n,th.n{{text-align:right;font-family:var(--f-data)}}
tr.low td{{color:var(--muted)}}
.grid td,.grid th{{text-align:right;font-family:var(--f-data);white-space:nowrap}}
.grid .t{{text-align:left;font-family:var(--f-text)}}
.bar{{display:grid;grid-template-columns:minmax(120px,1fr) 2fr auto;gap:8px;align-items:center;margin:4px 0}}
.bar .track{{background:var(--surface);height:10px;border-radius:5px;overflow:hidden}}
.bar .fill{{background:var(--accent);height:100%}} .bar>span:first-child{{min-width:0}}
@container (max-width:560px){{.bar{{grid-template-columns:minmax(0,1fr) auto}}
.bar .track{{grid-column:1/-1;grid-row:2}}}}
@container (max-width:380px){{.bar{{grid-template-columns:1fr}} .bar .track{{grid-row:3}}}}
.n{{font-family:var(--f-data)}}
.tag{{font:12px var(--f-data);border:1px solid currentColor;border-radius:4px;padding:0 6px;margin-left:6px;
  display:inline-block;white-space:nowrap}}
.bad{{color:var(--bad)}} .warn{{color:var(--warn)}} .mute{{color:var(--mute)}} .ok{{color:var(--accent)}}
svg{{width:100%;height:auto;display:block}} svg text{{fill:var(--muted);font:11px var(--f-data)}}
svg .axis{{stroke:var(--line)}} svg .s0{{stroke:var(--accent)}} svg .s1{{stroke:var(--muted);stroke-dasharray:4 3}}
svg .mark{{fill:var(--warn)}}
.ci{{display:block;font-size:11px;color:var(--muted);white-space:nowrap}}
.key{{display:inline-block;width:18px;border-top:2px solid var(--accent);vertical-align:middle;margin:0 6px 0 12px}}
.key.s1{{border-top:2px dashed var(--muted)}} .legend .key:first-child{{margin-left:0}}
.sr-only{{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}}
footer{{margin-top:32px;font-size:12px;color:var(--muted)}}
""".strip()


def contrast(a: str, b: str) -> float:
    """Razón de contraste WCAG 2 entre dos colores `#RRGGBB`."""

    def luminance(color: str) -> float:
        channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)
