"""Tabla `runs`: un paso = una racha de hits consecutivos en el mismo nodo (spec 01 §4)."""

from __future__ import annotations

import polars as pl

from ja.config import START, Journey

SESSION_KEY = ["user_id", "session_id"]
RUN_COLUMNS = [
    "journey_id", "user_id", "session_id", "run_idx", "state", "run_start_ts", "hits_in_run", "dwell_run",
    "is_exit_run", "prev_run_state", "is_revisit", "is_pingpong",
]  # fmt: skip


def collapse_runs(events: pl.DataFrame) -> pl.DataFrame:
    """Rachas de la visita completa (`full_run_idx` empieza en 1 por sesión)."""
    new_run = pl.col("is_entry") | (pl.col("state") != pl.col("prev_state"))
    with_run = events.with_columns(new_run.cast(pl.Int64).cum_sum().over(SESSION_KEY).alias("full_run_idx"))
    has_dwell = pl.col("secs_to_next").is_not_null().any()
    return (
        with_run.group_by([*SESSION_KEY, "full_run_idx"], maintain_order=True)
        .agg(
            pl.col("state").first(),
            pl.col("ts").first().alias("run_start_ts"),
            pl.len().cast(pl.Int64).alias("hits_in_run"),
            pl.when(has_dwell).then(pl.col("secs_to_next").sum()).otherwise(None).alias("dwell_run"),
        )
        .sort([*SESSION_KEY, "full_run_idx"])
    )


def start_positions(full_runs: pl.DataFrame, start_at: list[str]) -> pl.DataFrame:
    """Por sesión: `start_step` (paso de la visita donde empieza el journey) y `pre_start_node`.

    Sin `start_at` todas empiezan en el paso 1. Las que nunca tocan un nodo de inicio no aparecen.
    """
    if not start_at:
        return full_runs.group_by(SESSION_KEY).agg(
            pl.lit(1, dtype=pl.Int64).alias("start_step"),
            pl.lit(None, dtype=pl.String).alias("pre_start_node"),
        )
    starts = (
        full_runs.filter(pl.col("state").is_in(start_at))
        .group_by(SESSION_KEY)
        .agg(pl.col("full_run_idx").min().alias("start_step"))
    )
    before = full_runs.select(
        *SESSION_KEY,
        (pl.col("full_run_idx") + 1).alias("start_step"),
        pl.col("state").alias("pre_start_node"),
    )
    return starts.join(before, on=[*SESSION_KEY, "start_step"], how="left")


def build_runs(events: pl.DataFrame, journey: Journey) -> tuple[pl.DataFrame, pl.DataFrame]:
    """`runs` recortadas al inicio del journey y la tabla de inicios por sesión."""
    full_runs = collapse_runs(events)
    starts = start_positions(full_runs, list(journey.config.sessions.start_at))
    runs = full_runs.join(starts.select(*SESSION_KEY, "start_step"), on=SESSION_KEY, how="inner").filter(
        pl.col("full_run_idx") >= pl.col("start_step")
    )
    runs = runs.sort([*SESSION_KEY, "full_run_idx"]).with_columns(
        (pl.col("full_run_idx") - pl.col("start_step") + 1).alias("run_idx")
    )
    seen_before = pl.int_range(pl.len()).over([*SESSION_KEY, "state"]) > 0
    runs = runs.with_columns(
        (pl.col("run_idx") == pl.col("run_idx").max().over(SESSION_KEY)).alias("is_exit_run"),
        pl.col("state").shift(1).over(SESSION_KEY).fill_null(START).alias("prev_run_state"),
        seen_before.alias("is_revisit"),
        (pl.col("state") == pl.col("state").shift(2).over(SESSION_KEY)).fill_null(False).alias("is_pingpong"),
        pl.lit(journey.config.journey_id).alias("journey_id"),
    )
    return runs.select(RUN_COLUMNS), starts
