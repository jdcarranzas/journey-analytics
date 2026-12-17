"""Catálogo de métricas de los reportes (D1 de la tanda 06, spec 07 §4.4).

Cada `key` dice de qué tabla y columna sale un número, con qué filtros se puede pedir, cómo se agrega y con qué formato
se muestra. Un KPI, oración, tarjeta o referencia con una `key` fuera del catálogo es error, y `resolve` vuelve a sacar
el valor de las tablas de la corrida: así se rastrea cada número de una página.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

import polars as pl

from ja.reports.fmt import Kind

Agg = Literal["value", "count", "sum", "max", "min", "list"]
Scalar = str | int | float | bool | None
Where = Mapping[str, Scalar | list[Scalar]]


@dataclass(frozen=True)
class Metric:
    table: str
    column: str
    agg: Agg  # value: la única fila que queda; list: la columna en el orden de `order`
    fmt: Kind | Literal["text"]
    filters: tuple[str, ...] = ()  # columnas por las que se puede filtrar (meta, grupo…)
    order: str | None = None
    path: str | None = None  # dentro de una columna JSON (`facts_json`): claves separadas por punto


_GROUP = ("segment", "segment_value")
_ROUTE = (*_GROUP, "goal", "path_key")
_PAGE = (*_GROUP, "goal", "state")
_VIEW = (*_GROUP, "view", "category")


def _fact(path: str, fmt: Kind | Literal["text"]) -> Metric:
    return Metric("eda_summary", "facts_json", "value", fmt, path=path)


CATALOG: dict[str, Metric] = {
    # Explore
    "explore.window_days": _fact("journey.window_days", "int"),
    "explore.window_start": _fact("journey.window_start", "text"),
    "explore.window_end": _fact("journey.window_end", "text"),
    "explore.sessions": _fact("volume.sessions", "int"),
    "explore.users": _fact("volume.users", "int"),
    "explore.avg_daily_sessions": _fact("volume.avg_daily_sessions", "num"),
    "explore.pages_for_80pct": _fact("nodes.states_for_80pct_sessions", "int"),
    "explore.distinct_pages": _fact("volume.distinct_states", "int"),
    "explore.daily_dates": Metric("eda_daily", "date", "list", "text", ("is_anomalous", "is_missing"), order="date"),
    "explore.daily_sessions": Metric("eda_daily", "sessions", "list", "int", order="date"),
    "explore.daily_expected": Metric("eda_daily", "sessions_expected", "list", "num", order="date"),
    "explore.unusual_days": Metric("eda_daily", "date", "count", "int", ("is_anomalous", "is_missing")),
    "explore.checks": Metric("eda_data_card", "check", "count", "int", ("status",)),
    "explore.check_value": Metric("eda_data_card", "value", "value", "num", ("check",)),
    "explore.page_session_share": Metric(
        "eda_state_stability", "overall_session_share", "list", "pct", ("state",), order="state"
    ),
    "explore.segment_sessions": Metric(
        "segment_coverage", "sessions", "list", "int", ("analysis", "segment"), order="segment_value"
    ),
    "explore.finding": Metric("eda_findings", "headline", "value", "text", ("finding_id",)),
    # Friction
    **{
        f"friction.{name}_{part}": Metric("outcome_summary", f"{name}_{part}", "value", "pct", _GROUP)
        for name in ("goal", "multipage")
        for part in ("rate", "ci_low", "ci_high")
    },
    "friction.pages_by_reading": Metric("step_metrics", "state", "count", "int", (*_GROUP, "friction_reading")),
    "friction.score": Metric("step_metrics", "friction_score", "value", "pct", (*_GROUP, "state")),
    "friction.ci_low": Metric("step_metrics", "friction_ci_low", "value", "pct", (*_GROUP, "state")),
    "friction.ci_high": Metric("step_metrics", "friction_ci_high", "value", "pct", (*_GROUP, "state")),
    "friction.base": Metric("step_metrics", "base_friction", "value", "pct", (*_GROUP, "state")),
    **{
        f"friction.cost_{unit}{part}": Metric(
            "step_metrics",
            f"friction_cost_{unit}{part}",
            "value",
            "num" if unit == "pts" else "steps",
            (*_GROUP, "state"),
        )
        for unit in ("pts", "steps")
        for part in ("", "_ci_low", "_ci_high")
    },
    "friction.p_goal": Metric("step_metrics", "p_goal", "value", "pct", (*_GROUP, "state")),
    "friction.funnel_completed": Metric("funnel_summary", "completed_rate", "value", "pct", (*_GROUP, "funnel")),
    "friction.funnel_started": Metric("funnel_summary", "sessions_entry", "value", "int", (*_GROUP, "funnel")),
    "friction.edge_prob": Metric("edges", "prob", "value", "pct", (*_GROUP, "src", "dst")),
    # Paths
    "paths.routes": Metric(
        "path_summary", "path_key", "count", "int", (*_GROUP, "goal", "volume_rank", "eligible", "efficiency_tier")
    ),
    "paths.base_rate": Metric("path_summary", "base_rate", "max", "pct", (*_GROUP, "goal")),  # igual en todo el grupo
    "paths.route_rate": Metric("path_summary", "goal_rate", "value", "pct", _ROUTE),
    "paths.route_ci_low": Metric("path_summary", "ci_low", "value", "pct", _ROUTE),
    "paths.route_ci_high": Metric("path_summary", "ci_high", "value", "pct", _ROUTE),
    "paths.route_sessions": Metric("path_summary", "sessions", "value", "int", _ROUTE),
    "paths.content_share": Metric("attribution", "content_share", "value", "pct", _PAGE),
    "paths.last_touch_content": Metric("attribution", "last_touch_content", "value", "pct", _PAGE),
    "paths.per_reach": Metric("attribution", "removal_effect_per_reach", "value", "steps", _PAGE),
    "paths.removal_effect": Metric("attribution", "removal_effect", "value", "pct", _PAGE),
    "paths.re_low": Metric("attribution", "re_low", "value", "pct", _PAGE),
    "paths.re_high": Metric("attribution", "re_high", "value", "pct", _PAGE),
    # Marco de etapas (JA-51)
    "framework.share": Metric("framework_summary", "share", "value", "pct", _VIEW),
    "framework.ci_low": Metric("framework_summary", "ci_low", "value", "pct", _VIEW),
    "framework.ci_high": Metric("framework_summary", "ci_high", "value", "pct", _VIEW),
    "framework.sessions": Metric("framework_summary", "sessions", "value", "int", _VIEW),
    "framework.base": Metric("framework_summary", "base_sessions", "value", "int", _VIEW),
    "framework.returns_share": Metric("framework_returns", "share", "value", "pct", _GROUP),
    "framework.returns_ci_low": Metric("framework_returns", "ci_low", "value", "pct", _GROUP),
    "framework.returns_ci_high": Metric("framework_returns", "ci_high", "value", "pct", _GROUP),
    "framework.returns_users": Metric("framework_returns", "users", "value", "int", _GROUP),
    # Reporte completo: una sección por tabla (las filas de la tabla, por grupo)
    **{
        f"full.{table}": Metric(table, "journey_id", "count", "int", ("goal", *_GROUP))
        for table in (
            "eda_data_card",
            "eda_findings",
            "eda_daily",
            "eda_state_stability",
            "eda_state_weekly",
            "eda_navigation_drift",
            "node_ranking",
            "outcome_summary",
            "step_metrics",
            "funnel_summary",
            "intent_validation",
            "engagement_depth",
            "engagement_by_position",
            "edges",
            "friction_pairs",
            "loops",
            "link_gaps",
            "markov_absorption",
            "markov_path_states",
            "path_summary",
            "path_entropy",
            "attribution",
            "page_value",
            "framework_summary",
            "framework_returns",
        )
    },
}
# "Vs the previous week" (JA-55, D8): cada métrica también se lee de su foto en `history/<tabla>`, filtrada por
# `as_of_date` (ISO). Solo resuelven las de tablas "foto semanal" (spec 07 §2).
CATALOG.update(
    {
        f"prev.{key}": Metric(f"history/{m.table}", m.column, m.agg, m.fmt, (*m.filters, "as_of_date"), m.order, m.path)
        for key, m in CATALOG.items()
        if not key.startswith("full.")
    }
)


class CatalogError(ValueError):
    pass


def metric(key: str) -> Metric:
    if key not in CATALOG:
        raise CatalogError(f"'{key}' no está en el catálogo de métricas (ja.reports.catalog)")
    return CATALOG[key]


def check_where(key: str, where: Where) -> None:
    allowed = metric(key).filters
    extra = sorted(set(where) - set(allowed))
    if extra:
        raise CatalogError(f"'{key}' no se filtra por {extra}; filtros permitidos: {list(allowed)}")


def resolve(key: str, where: Where, tables: Mapping[str, pl.DataFrame]) -> Any:
    """El valor de `key` con el filtro `where`, sacado de nuevo de las tablas de la corrida."""
    m = metric(key)
    check_where(key, where)
    if m.table not in tables:
        raise CatalogError(f"'{key}': la corrida no tiene la tabla {m.table}")
    frame = tables[m.table]
    if m.table.startswith("history/"):
        frame = frame.with_columns(pl.col("as_of_date").cast(pl.String))
    for column, value in where.items():
        frame = frame.filter(pl.col(column).is_in(value) if isinstance(value, list) else pl.col(column) == value)
    values = frame.sort(m.order)[m.column] if m.order else frame[m.column]
    if m.path is not None:
        return _dig(_one(key, where, values), m.path)
    if m.agg == "list":
        return values.to_list()
    if m.agg == "count":
        return values.len()
    if m.agg == "value":
        return _one(key, where, values)
    return getattr(values, m.agg)()


def _one(key: str, where: Where, values: pl.Series) -> Any:
    if values.len() != 1:
        raise CatalogError(f"'{key}' con {dict(where)} da {values.len()} filas; se esperaba 1")
    return values.item()


def _dig(text: str, path: str) -> Any:
    value: Any = json.loads(text)
    for part in path.split("."):
        value = value[part]
    return value
