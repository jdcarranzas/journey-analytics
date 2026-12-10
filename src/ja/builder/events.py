"""Tabla `events`: un hit por fila, ordenado dentro de la sesión (spec 01 §3)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import polars as pl

from ja.builder.nodes import apply_node_cap, framework_warnings, normalize_states
from ja.builder.source import SourceStats, read_source
from ja.config import Journey

SESSION_KEY = ["user_id", "session_id"]
EVENT_COLUMNS = [
    "journey_id", "user_id", "session_id", "hit_id", "state_raw", "state", "ts", "dwell_reported",
    "visit_num", "order_tiebreak", "hit_idx", "prev_state", "next_state", "secs_to_next", "is_entry",
    "same_ts_as_prev",
]  # fmt: skip


@dataclass
class EventsResult:
    events: pl.DataFrame
    node_ranking: pl.DataFrame | None
    stats: SourceStats


def order_hits(frame: pl.DataFrame) -> pl.DataFrame:
    """Orden: usuario, sesión, timestamp, `order_tiebreak`, `event_id` y la fila de origen (llave única)."""
    keys = [*SESSION_KEY, "ts", "order_tiebreak", "hit_id", "_row"]
    return frame.sort(keys, nulls_last=True)


def derive_event_columns(frame: pl.DataFrame) -> pl.DataFrame:
    """`hit_idx`, vecinos, `secs_to_next` (respaldo: `dwell` reportado), `is_entry`, `same_ts_as_prev`."""
    over = SESSION_KEY
    next_ts = pl.col("ts").shift(-1).over(over)
    prev_ts = pl.col("ts").shift(1).over(over)
    gap = (next_ts - pl.col("ts")).dt.total_seconds().cast(pl.Float64)
    fallback = pl.when(pl.col("dwell_reported") >= 0).then(pl.col("dwell_reported")).otherwise(None)
    return frame.with_columns(
        (pl.int_range(pl.len(), dtype=pl.Int64).over(over) + 1).alias("hit_idx"),
        pl.col("state").shift(1).over(over).alias("prev_state"),
        pl.col("state").shift(-1).over(over).alias("next_state"),
        pl.when(next_ts.is_null()).then(fallback).otherwise(gap).alias("secs_to_next"),
        (pl.int_range(pl.len()).over(over) == 0).alias("is_entry"),
        (prev_ts.is_not_null() & (prev_ts == pl.col("ts"))).alias("same_ts_as_prev"),
    )


def build_events(journey: Journey, now: datetime | None) -> EventsResult:
    """Fuente → hits normalizados y ordenados con su tiempo en página."""
    config = journey.config
    frame, stats = read_source(config, now)
    frame = normalize_states(frame, journey)
    frame, ranking = apply_node_cap(frame, journey)
    stats.warnings.extend(framework_warnings(frame, journey))
    frame = derive_event_columns(order_hits(frame))
    segments = list(config.segments.columns)
    events = frame.with_columns(pl.lit(config.journey_id).alias("journey_id")).select(
        [*EVENT_COLUMNS, *segments]
    )
    return EventsResult(events=events, node_ranking=ranking, stats=stats)
