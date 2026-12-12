"""Actividad por página (`step_metrics` I, spec 04 §2), sobre los pasos (`runs`) de las sesiones de un grupo.

Por página:

- `visits`: pasos en la página; `sessions`: sesiones con algún paso en ella; `entries`: sesiones cuyo primer paso es
  ella.
- `entry_share` = `entries` / sesiones del grupo; `session_reach` = `sessions` / sesiones del grupo.
- Sobre `visits`: `exit_rate` (el paso es el último de la sesión), `to_other_terminal_rate` (el paso siguiente es un
  nodo de `other_terminals`), `revisit_rate` (`is_revisit`) y `pingpong_rate` (`is_pingpong`).
- `p50_secs`: mediana de `dwell_run` de los pasos con un paso siguiente (el último paso no tiene tiempo medido) y
  `dwell_run` no nulo.
- `is_structural`: la página está en `structural_nodes` de la config.
"""

from __future__ import annotations

import polars as pl

SESSION_KEY = ["user_id", "session_id"]
ACTIVITY_COLUMNS = [
    "state", "is_structural", "sessions", "visits", "entries", "entry_share", "session_reach", "exit_rate",
    "to_other_terminal_rate", "revisit_rate", "pingpong_rate", "p50_secs",
]  # fmt: skip


def step_activity(runs: pl.DataFrame, n_sessions: int, structural: list[str], terminals: list[str]) -> pl.DataFrame:
    """Una fila por página con pasos en `runs` (los de un grupo), en orden alfabético."""
    next_state = pl.col("state").shift(-1).over(SESSION_KEY, order_by="run_idx")
    steps = runs.with_columns(next_state.alias("_next"))
    visits = pl.len()
    activity = steps.group_by("state").agg(
        pl.struct(SESSION_KEY).n_unique().cast(pl.Int64).alias("sessions"),
        visits.cast(pl.Int64).alias("visits"),
        (pl.col("run_idx") == 1).sum().cast(pl.Int64).alias("entries"),
        (pl.col("is_exit_run").sum() / visits).alias("exit_rate"),
        (pl.col("_next").is_in(terminals).sum() / visits).alias("to_other_terminal_rate"),
        (pl.col("is_revisit").sum() / visits).alias("revisit_rate"),
        (pl.col("is_pingpong").sum() / visits).alias("pingpong_rate"),
        pl.col("dwell_run").filter(~pl.col("is_exit_run")).drop_nulls().median().alias("p50_secs"),
    )
    return (
        activity.with_columns(
            pl.col("state").is_in(structural).alias("is_structural"),
            (pl.col("entries") / n_sessions).alias("entry_share"),
            (pl.col("sessions") / n_sessions).alias("session_reach"),
        )
        .select(ACTIVITY_COLUMNS)
        .sort("state")
    )
