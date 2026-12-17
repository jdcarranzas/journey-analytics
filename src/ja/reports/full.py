"""Reporte completo por etapa (JA-46, spec 07 §4): la página resumida arriba y luego una sección por tabla de la etapa.

Mismo modelo (`ja-report/1` con `page = full`) y mismo renderer que la resumida. Cada tabla va por grupo (D8): `ALL`
primero y luego cada segmento (y por meta en Paths), con las filas `low_confidence` en tenue. Sin las tablas por sesión
ni por paso (D8). Una tabla que la corrida no tiene no aparece. Cada grupo muestra hasta `MAX_ROWS` filas, en el orden
de la tabla; la tabla entera está en `tables/`.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import polars as pl

from ja.friction.groups import ALL
from ja.reports.fmt import fmt
from ja.reports.model import Block, Card, Element, Report
from ja.reports.page import Source

MAX_ROWS = 50
GROUP_COLUMNS = ("goal", "segment", "segment_value")
HIDDEN = ("journey_id", *GROUP_COLUMNS, "low_confidence")
FULL_TABLES: dict[str, tuple[str, ...]] = {
    "explore": ("eda_data_card", "eda_findings", "eda_daily", "eda_state_stability", "eda_state_weekly",
                "eda_navigation_drift", "node_ranking"),
    "friction": ("outcome_summary", "step_metrics", "funnel_summary", "intent_validation", "engagement_depth",
                 "engagement_by_position", "edges", "friction_pairs", "loops", "link_gaps", "markov_absorption",
                 "markov_path_states"),
    "paths": ("path_summary", "path_entropy", "attribution", "page_value"),
    "framework": ("framework_summary", "framework_returns"),
}  # fmt: skip


def full_report(summary: Report, src: Source) -> Report:
    sections = [b for table in FULL_TABLES[summary.header.stage] if src.has(table) for b in [_section(src, table)]]
    header = summary.header.model_copy(update={"page": "full"})
    return summary.model_copy(update={"header": header, "blocks": [*summary.blocks, *sections]})


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int | float):
        return fmt(value, "raw")
    if isinstance(value, date | datetime):
        return value.isoformat()
    if isinstance(value, list):
        return " › ".join(str(v) for v in value)  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    return str(value)


def _groups(frame: pl.DataFrame) -> list[tuple[tuple[Any, ...], pl.DataFrame]]:
    keys = [c for c in GROUP_COLUMNS if c in frame.columns]
    if not keys:
        return [((), frame)]
    first = [pl.col(c) != ALL for c in keys if c.startswith("segment")]
    order = frame.select(keys).unique().sort([*first, *keys]) if first else frame.select(keys).unique().sort(keys)
    return [(row, frame.filter(pl.all_horizontal(pl.col(c) == v for c, v in zip(keys, row, strict=True))))
            for row in order.rows()]  # fmt: skip


def _section(src: Source, table: str) -> Block:
    frame = src.tables[table]
    columns = [c for c in frame.columns if c not in HIDDEN]
    numeric = [frame[c].dtype.is_numeric() for c in columns]
    cards: list[Card] = []
    for key, rows in _groups(frame):
        shown = rows.head(MAX_ROWS)
        low = shown["low_confidence"].to_list() if "low_confidence" in shown.columns else [False] * shown.height
        data = {"columns": columns, "numeric": numeric, "low": low,
                "rows": [[_cell(v) for v in row] for row in shown.select(columns).rows()]}  # fmt: skip
        elements = [Element(type="table", data=data)]
        if rows.height > MAX_ROWS:
            note = (
                f"First {MAX_ROWS} of {rows.height:,} rows, in table order; the whole table is tables/{table}.parquet."
            )
            elements.append(Element(type="note", data={"text": note}))
        label = " · ".join([*(str(k) for k in key if k != ALL), *(["All sessions"] if ALL in key else [])])
        title = f"{table} · {label}" if label else table
        cards.append(Card(key=f"full.{table}", title=title, elements=elements))
    return Block(layout="full", cards=cards)
