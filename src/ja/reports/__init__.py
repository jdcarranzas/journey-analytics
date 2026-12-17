"""Reportes (spec 07 §4): por etapa, una página resumida HTML y su modelo JSON `ja-report/1`.

Etapa `reports` de `ja run`: lee las tablas ya calculadas, no recalcula nada, y escribe `<out>/reports/<stage>.json` y
`<stage>.html`, y el reporte completo `<stage>_full.html`. El HTML sale solo del JSON (`ja.reports.render`).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path

import polars as pl

from ja.config import Journey
from ja.reports.explore import explore_page
from ja.reports.framework import framework_page
from ja.reports.friction import friction_page
from ja.reports.full import full_report
from ja.reports.model import Report
from ja.reports.page import Source
from ja.reports.paths import paths_page
from ja.reports.previous import with_previous
from ja.reports.render import render

__all__ = ["PAGES", "build_reports", "write_reports"]

# Una página que no aplica (p. ej. Paths sin metas) devuelve None y no se escribe.
PAGES: dict[str, Callable[[Source], Report | None]] = {
    "explore": explore_page,
    "friction": friction_page,
    "paths": paths_page,
    "framework": framework_page,
}


def build_reports(tables: Mapping[str, pl.DataFrame], journey: Journey, updated: str) -> dict[str, Report]:
    src = Source(tables, journey, updated)
    """Por etapa, su página resumida (`<stage>`) y su reporte completo (`<stage>_full`)."""
    out: dict[str, Report] = {}
    for stage, page in PAGES.items():
        summary = page(src)
        if summary is not None:
            summary = summary.model_copy(update={"kpis": [with_previous(src, k) for k in summary.kpis]})
            out[stage], out[f"{stage}_full"] = summary, full_report(summary, src)
    return out


def write_reports(reports: Mapping[str, Report], out_dir: Path) -> None:
    """Reescribe `<out_dir>/reports/`: un JSON legible y su HTML por etapa."""
    target = out_dir / "reports"
    target.mkdir(parents=True, exist_ok=True)
    for stale in [*target.glob("*.json"), *target.glob("*.html")]:
        stale.unlink()
    for name, report in reports.items():
        if report.header.page == "summary":  # el completo lleva su JSON solo embebido en el HTML (D8)
            data = report.model_dump(mode="json", by_alias=True)
            text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
            (target / f"{name}.json").write_text(text, encoding="utf-8", newline="\n")
        (target / f"{name}.html").write_text(render(report), encoding="utf-8", newline="\n")
