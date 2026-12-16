"""Catálogo de métricas de los reportes (D1 de la tanda 06, spec 07 §4.3).

Cada `key` dice de qué tabla y columna sale un número, con qué filtros se puede pedir, cómo se agrega y con qué formato
se muestra. Un KPI, oración, tarjeta o referencia con una `key` fuera del catálogo es error, y `resolve` vuelve a sacar
el valor de las tablas de la corrida: así se rastrea cada número de una página.
"""

from __future__ import annotations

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


CATALOG: dict[str, Metric] = {
    # Explore
    "explore.daily_sessions": Metric("eda_daily", "sessions", "list", "int", order="date"),
    "explore.daily_expected": Metric("eda_daily", "sessions_expected", "list", "num", order="date"),
    "explore.unusual_days": Metric("eda_daily", "date", "count", "int", ("is_anomalous", "is_missing")),
    "explore.checks_to_review": Metric("eda_data_card", "check", "count", "int", ("status",)),
}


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
    for column, value in where.items():
        frame = frame.filter(pl.col(column).is_in(value) if isinstance(value, list) else pl.col(column) == value)
    values = frame.sort(m.order)[m.column] if m.order else frame[m.column]
    if m.agg == "list":
        return values.to_list()
    if m.agg == "count":
        return values.len()
    if m.agg == "value":
        if values.len() != 1:
            raise CatalogError(f"'{key}' con {dict(where)} da {values.len()} filas en {m.table}; se esperaba 1")
        return values.item()
    return getattr(values, m.agg)()
