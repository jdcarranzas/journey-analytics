"""Huecos de enlace (`link_gaps`, spec 04 §8): páginas que se visitan juntas pero rara vez una justo después de la otra.

Por par de páginas de contenido (`a` < `b`) que coinciden en alguna sesión del grupo:

- `co_visit_lift` = P(ambas) ÷ (P(a)·P(b)): > 1 = coinciden más de lo que se esperaría si fueran independientes.
- `sessions_direct`: sesiones con un movimiento a → b o b → a; `direct_share` = directas ÷ ambas; `detour_sessions` =
  las que ven ambas sin ese movimiento.
- `link_reading`: `possible_missing_link` (lift alto, casi nunca directas y volumen suficiente), `linked` (a menudo
  directas) o `weak_association`.
"""

from __future__ import annotations

import polars as pl

from ja.config.models import ThresholdsConfig

SESSION_KEY = ["user_id", "session_id"]
LINK_COLUMNS = [
    "a", "b", "sessions_a", "sessions_b", "sessions_both", "co_visit_lift", "sessions_direct", "direct_share",
    "detour_sessions", "link_reading",
]  # fmt: skip


def link_gaps(runs: pl.DataFrame, n_sessions: int, excluded: list[str], limits: ThresholdsConfig) -> pl.DataFrame:
    """`excluded`: estructurales y las páginas que no son una página (`_MISSING`, el resto del tope)."""
    visited = runs.filter(~pl.col("state").is_in(excluded)).select(*SESSION_KEY, "state").unique()
    per_page = visited.group_by("state").agg(pl.len().cast(pl.Int64).alias("n"))
    both = (
        visited.rename({"state": "a"})
        .join(visited.rename({"state": "b"}), on=SESSION_KEY)
        .filter(pl.col("a") < pl.col("b"))
        .group_by("a", "b")
        .agg(pl.len().cast(pl.Int64).alias("sessions_both"))
    )
    lift = pl.col("sessions_both") * n_sessions / (pl.col("sessions_a") * pl.col("sessions_b"))
    missing = (
        (pl.col("co_visit_lift") >= limits.link_min_lift)
        & (pl.col("direct_share") < limits.link_missing_max_share)
        & (pl.col("sessions_both") >= limits.min_page_sessions)
    )
    return (
        both.join(per_page.rename({"state": "a", "n": "sessions_a"}), on="a")
        .join(per_page.rename({"state": "b", "n": "sessions_b"}), on="b")
        .join(_direct(runs), on=["a", "b"], how="left")
        .with_columns(pl.col("sessions_direct").fill_null(0))
        .with_columns(
            lift.alias("co_visit_lift"),
            (pl.col("sessions_direct") / pl.col("sessions_both")).alias("direct_share"),
            (pl.col("sessions_both") - pl.col("sessions_direct")).alias("detour_sessions"),
        )
        .with_columns(
            pl.when(missing)
            .then(pl.lit("possible_missing_link"))
            .when(pl.col("direct_share") >= limits.link_linked_min_share)
            .then(pl.lit("linked"))
            .otherwise(pl.lit("weak_association"))
            .alias("link_reading")
        )
        .select(LINK_COLUMNS)
        .sort("a", "b")
    )


def _direct(runs: pl.DataFrame) -> pl.DataFrame:
    """Por par sin orden: sesiones con algún movimiento entre las dos páginas, en cualquier sentido."""
    pair = pl.col("state"), pl.col("prev_run_state")
    return (
        runs.filter(pl.col("run_idx") > 1)
        .select(*SESSION_KEY, pl.min_horizontal(*pair).alias("a"), pl.max_horizontal(*pair).alias("b"))
        .unique()
        .group_by("a", "b")
        .agg(pl.len().cast(pl.Int64).alias("sessions_direct"))
    )
