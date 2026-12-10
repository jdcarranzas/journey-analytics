"""Lectura de la fuente: columnas, duplicados, llaves inválidas, recorte y muestreo (spec 01 §1, §6)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path

import polars as pl

from ja.config import JourneyConfig

TS_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S%.f", "%Y-%m-%dT%H:%M:%S%.f")


@dataclass
class SourceStats:
    """Qué filas salieron de la base y por qué (lo usan Explore y los verificadores)."""

    rows_read: int = 0
    duplicate_rows_removed: int = 0
    null_user_rows: int = 0
    null_session_rows: int = 0
    null_timestamp_rows: int = 0
    unparseable_timestamp_rows: int = 0
    future_timestamp_rows: int = 0
    out_of_range_rows: int = 0
    sampled_out_rows: int = 0
    rows_kept: int = 0
    now: str | None = None
    warnings: list[str] = field(default_factory=list[str])


def resolve_now(value: datetime | date | None) -> datetime | None:
    """`run.now` como instante: una fecha sola significa el final de ese día (incluido)."""
    if value is None or isinstance(value, datetime):
        return value
    return datetime.combine(value + timedelta(days=1), time()) - timedelta(microseconds=1)


def read_raw(path: str | Path) -> pl.DataFrame:
    path = Path(path)
    if path.suffix.lower() == ".csv":
        return pl.read_csv(path, infer_schema=False)
    return pl.read_parquet(path)


def _str_col(name: str) -> pl.Expr:
    value = pl.col(name).cast(pl.String).str.strip_chars()
    return pl.when(value == "").then(None).otherwise(value)


def _parse_ts(raw: pl.DataFrame, name: str) -> pl.Expr:
    dtype = raw.schema[name]
    if dtype == pl.Datetime or dtype == pl.Date:
        return pl.col(name).cast(pl.Datetime("us"))
    text = pl.col(name).cast(pl.String).str.strip_chars()
    parsed = [text.str.strptime(pl.Datetime("us"), format=f, strict=False) for f in TS_FORMATS]
    return pl.coalesce(parsed)


def map_columns(raw: pl.DataFrame, config: JourneyConfig) -> pl.DataFrame:
    """Columnas con nombre de rol (`user_id`, `session_id`, …) + segmentos + `_row` (desempate estable)."""
    cols = config.columns
    optional: list[tuple[str | None, str, pl.DataType]] = [
        (cols.order_tiebreak, "order_tiebreak", pl.Int64()),
        (cols.dwell, "dwell_reported", pl.Float64()),
        (cols.visit_num, "visit_num", pl.Int64()),
    ]
    exprs: list[pl.Expr] = [
        pl.int_range(pl.len(), dtype=pl.Int64).alias("_row"),
        _str_col(cols.user).alias("user_id"),
        _str_col(cols.session).alias("session_id"),
        pl.col(cols.timestamp).cast(pl.String).alias("ts_raw"),
        _parse_ts(raw, cols.timestamp).alias("ts"),
        pl.col(cols.node).cast(pl.String).alias("state_raw"),
        pl.col(cols.event_id).cast(pl.String).alias("hit_id"),
    ]
    for source, target, dtype in optional:
        expr = pl.col(source).cast(dtype, strict=False) if source else pl.lit(None, dtype=dtype)
        exprs.append(expr.alias(target))
    exprs += [_str_col(column).alias(name) for name, column in config.segments.columns.items()]
    return raw.select(exprs)


def keep_user(seed: int, user: str, pct: float) -> bool:
    """Muestreo determinista por usuario: hash estable de (semilla, id)."""
    digest = hashlib.sha256(f"{seed}:{user}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % 1_000_000 < round(pct * 10_000)


def _drop(frame: pl.DataFrame, condition: pl.Expr) -> tuple[pl.DataFrame, int]:
    kept = frame.filter(~condition)
    return kept, frame.height - kept.height


def read_source(config: JourneyConfig, now: datetime | None) -> tuple[pl.DataFrame, SourceStats]:
    """Hits con llaves válidas, sin duplicados exactos, dentro del rango y la muestra."""
    raw = read_raw(config.source.path)
    stats = SourceStats(rows_read=raw.height, now=now.isoformat(sep=" ") if now else None)
    deduped = raw.unique(maintain_order=True)
    stats.duplicate_rows_removed = raw.height - deduped.height
    frame = map_columns(deduped, config)
    frame, stats.null_user_rows = _drop(frame, pl.col("user_id").is_null())
    frame, stats.null_session_rows = _drop(frame, pl.col("session_id").is_null())
    frame, stats.null_timestamp_rows = _drop(frame, pl.col("ts_raw").is_null())
    frame, stats.unparseable_timestamp_rows = _drop(frame, pl.col("ts").is_null())
    if now is not None:
        frame, stats.future_timestamp_rows = _drop(frame, pl.col("ts") > now)
    in_range = pl.lit(True)
    if config.source.date_start is not None:
        in_range &= pl.col("ts").dt.date() >= config.source.date_start
    if config.source.date_end is not None:
        in_range &= pl.col("ts").dt.date() <= config.source.date_end
    frame, stats.out_of_range_rows = _drop(frame, ~in_range)
    pct = config.run.sample_pct
    if pct is not None and pct < 100:
        users = frame.get_column("user_id").unique().sort().to_list()
        kept_users = [u for u in users if keep_user(config.run.seed, u, pct)]
        frame, stats.sampled_out_rows = _drop(frame, ~pl.col("user_id").is_in(kept_users))
    stats.rows_kept = frame.height
    return frame.drop("ts_raw"), stats
