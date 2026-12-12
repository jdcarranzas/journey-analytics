"""¿Qué páginas hacen que la gente siga? (spec 04 §4): estandarización indirecta por posición.

Sobre los pasos (`runs`) de un grupo, posiciones 1…`max_position` (`run_idx`):

- Por (página, posición): `visits`, `continuation_rate` (el paso no es el último), `base_continuation_rate` (todas las
  páginas en esa posición), `continuation_vs_base_pts` (×100), `expected_continuations` = visitas × base,
  `avg_remaining_steps` (`n_steps − run_idx`) y `low_confidence` (< `min_position_visits`).
- Por página: `engagement_index` = Σ continuaciones ÷ Σ esperadas, IC de Poisson exacto sobre las observadas ÷ las
  esperadas, y `engagement_reading` (`above` / `below` si todo el IC está sobre / bajo 1). Sin
  `include_start_nodes`, los nodos de inicio (`sessions.start_at`) no tienen índice; sí entran en la base.
"""

from __future__ import annotations

import polars as pl

from ja.stats import poisson_ci

POSITION_COLUMNS = [
    "state", "position", "visits", "continuation_rate", "base_continuation_rate", "continuation_vs_base_pts",
    "expected_continuations", "avg_remaining_steps", "low_confidence",
]  # fmt: skip
INDEX_COLUMNS = [
    "state", "observed_continuations", "expected_continuations", "engagement_index", "engagement_ci_low",
    "engagement_ci_high", "engagement_reading", "below_expected", "avg_remaining_steps",
]  # fmt: skip
SESSION_KEY = ["user_id", "session_id"]


def engagement_by_position(
    runs: pl.DataFrame, sessions: pl.DataFrame, max_position: int, min_visits: int
) -> pl.DataFrame:
    steps = (
        runs.filter(pl.col("run_idx") <= max_position)
        .join(sessions.select([*SESSION_KEY, "n_steps"]), on=SESSION_KEY)
        .with_columns(
            (~pl.col("is_exit_run")).alias("_continues"), (pl.col("n_steps") - pl.col("run_idx")).alias("_rest")
        )
    )
    base = steps.group_by(pl.col("run_idx").alias("position")).agg(
        pl.col("_continues").mean().alias("base_continuation_rate")
    )
    return (
        steps.group_by("state", pl.col("run_idx").alias("position"))
        .agg(
            pl.len().cast(pl.Int64).alias("visits"),
            pl.col("_continues").mean().alias("continuation_rate"),
            pl.col("_continues").sum().cast(pl.Int64).alias("_observed"),
            pl.col("_rest").mean().alias("avg_remaining_steps"),
        )
        .join(base, on="position")
        .with_columns(
            (100 * (pl.col("continuation_rate") - pl.col("base_continuation_rate"))).alias("continuation_vs_base_pts"),
            (pl.col("visits") * pl.col("base_continuation_rate")).alias("expected_continuations"),
            (pl.col("visits") < min_visits).alias("low_confidence"),
        )
        .sort("state", "position")
        .select([*POSITION_COLUMNS, "_observed"])
    )


def _reading(lo: float | None, hi: float | None) -> str | None:
    if lo is None or hi is None:
        return None
    return "above" if lo > 1 else "below" if hi < 1 else "typical"


def engagement_index(by_position: pl.DataFrame, skip: list[str]) -> pl.DataFrame:
    """Una fila por página con visitas en las posiciones comparadas (salvo `skip`)."""
    pages = (
        by_position.filter(~pl.col("state").is_in(skip))
        .group_by("state")
        .agg(
            pl.col("_observed").sum().cast(pl.Int64).alias("observed_continuations"),
            pl.col("expected_continuations").sum(),
            ((pl.col("avg_remaining_steps") * pl.col("visits")).sum() / pl.col("visits").sum()).alias(
                "avg_remaining_steps"
            ),
        )
        .sort("state")
    )
    rows: list[dict[str, object]] = []
    for state, observed, expected, remaining in pages.iter_rows():
        lo = hi = index = None
        if expected > 0:
            p_lo, p_hi = poisson_ci(observed)
            lo, hi, index = p_lo / expected, p_hi / expected, observed / expected
        reading = _reading(lo, hi)
        rows.append(
            {"state": state, "observed_continuations": observed, "expected_continuations": expected,
             "engagement_index": index, "engagement_ci_low": lo, "engagement_ci_high": hi,
             "engagement_reading": reading, "below_expected": reading == "below", "avg_remaining_steps": remaining}
        )  # fmt: skip
    schema = dict.fromkeys(INDEX_COLUMNS, pl.Float64) | {
        "state": pl.String, "observed_continuations": pl.Int64, "engagement_reading": pl.String,
        "below_expected": pl.Boolean,
    }  # fmt: skip
    return pl.DataFrame(rows, schema=schema, orient="row").select(INDEX_COLUMNS)
