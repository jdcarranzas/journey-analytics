"""Base de Explore (`eda_base`, spec 07 §1.3, decisión D1 de la tanda 02).

`eda_base` = hits **limpios** (los de `events`) de las visitas que **empiezan** dentro de la ventana de análisis, con
las columnas de `events` + `date` (fecha del hit), `week` (lunes de la semana del hit) y `hour` (hora del hit, 0–23).
Incluye también las visitas que no tocan un nodo de inicio (`sessions.start_at`): Explore mira todo el tráfico de la
fuente; los perfiles de sesión (JA-12) usan solo las sesiones del journey.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import polars as pl

SESSION_KEY = ["user_id", "session_id"]


def window_days_range(data_start: datetime, data_end: datetime, window_days: int | None) -> tuple[date, date]:
    """Primer y último día de la ventana: los últimos `window_days` días hasta el último día con datos (spec 01 §6)."""
    last_day = data_end.date()
    if window_days is None:
        return data_start.date(), last_day
    return max(data_start.date(), last_day - timedelta(days=window_days - 1)), last_day


def build_eda_base(events: pl.DataFrame, first_day: date) -> pl.DataFrame:
    """Hits de las visitas que empiezan el `first_day` o después, en el orden de `events`."""
    visit_start = pl.col("ts").min().over(SESSION_KEY)
    return events.filter(visit_start >= datetime.combine(first_day, datetime.min.time())).with_columns(
        pl.col("ts").dt.date().alias("date"),
        pl.col("ts").dt.truncate("1w").dt.date().alias("week"),
        pl.col("ts").dt.hour().cast(pl.Int8).alias("hour"),
    )
