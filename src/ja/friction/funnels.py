"""Embudos (`funnel_summary`, spec 04 §6), sobre `runs`; tasas como fracción.

Por embudo (`entry` → `complete`, con `interrupt` opcional):

- `sessions_entry`: sesiones que pasan por `entry`. Desde la **primera** entrada:
- `completed_rate`: llegan a `complete` en un paso posterior.
- `interrupt_next_rate`: el paso siguiente a la entrada es `interrupt`; `completed_rate_if_interrupt` /
  `..._if_no_interrupt` separan `completed_rate` por eso (nulas sin `interrupt` o sin sesiones en el grupo).
- `sessions_completed_without_entry`: sesiones que llegan a `complete` sin haber pasado antes por `entry` (pregunta
  de tracking para los dueños de los datos).
"""

from __future__ import annotations

import polars as pl

from ja.config.models import FunnelConfig

SESSION_KEY = ["user_id", "session_id"]
FUNNEL_COLUMNS = [
    "funnel", "entry_node", "complete_node", "interrupt_node", "sessions_entry", "completed_rate",
    "interrupt_next_rate", "completed_rate_if_interrupt", "completed_rate_if_no_interrupt",
    "sessions_completed_without_entry",
]  # fmt: skip


def _first(runs: pl.DataFrame, node: str, alias: str) -> pl.DataFrame:
    return runs.filter(pl.col("state") == node).group_by(SESSION_KEY).agg(pl.col("run_idx").min().alias(alias))


def _rate(flags: pl.Series) -> float | None:
    return float(flags.mean()) if flags.len() else None  # type: ignore[arg-type]


def funnel_row(runs: pl.DataFrame, funnel: FunnelConfig) -> dict[str, object]:
    entry = _first(runs, funnel.entry, "_entry")
    completes = runs.filter(pl.col("state") == funnel.complete).select(*SESSION_KEY, pl.col("run_idx").alias("_done"))
    after = (
        completes.join(entry, on=SESSION_KEY).filter(pl.col("_done") > pl.col("_entry")).select(SESSION_KEY).unique()
    )
    following = runs.select(*SESSION_KEY, (pl.col("run_idx") - 1).alias("_entry"), pl.col("state").alias("_next"))
    sessions = (
        entry.join(following, on=[*SESSION_KEY, "_entry"], how="left")
        .join(after.with_columns(pl.lit(True).alias("completed")), on=SESSION_KEY, how="left")
        .with_columns(
            pl.col("completed").fill_null(False),
            (pl.col("_next") == (funnel.interrupt or "")).fill_null(False).alias("interrupted"),
        )
    )
    first_done = _first(runs, funnel.complete, "_done")
    without = first_done.join(entry, on=SESSION_KEY, how="left").filter(
        pl.col("_entry").is_null() | (pl.col("_entry") > pl.col("_done"))
    )
    has_interrupt = funnel.interrupt is not None
    return {
        "funnel": funnel.name, "entry_node": funnel.entry, "complete_node": funnel.complete,
        "interrupt_node": funnel.interrupt, "sessions_entry": sessions.height,
        "completed_rate": _rate(sessions["completed"]),
        "interrupt_next_rate": _rate(sessions["interrupted"]) if has_interrupt else None,
        "completed_rate_if_interrupt":
            _rate(sessions.filter("interrupted")["completed"]) if has_interrupt else None,
        "completed_rate_if_no_interrupt":
            _rate(sessions.filter(~pl.col("interrupted"))["completed"]) if has_interrupt else None,
        "sessions_completed_without_entry": without.height,
    }  # fmt: skip


def funnel_summary(runs: pl.DataFrame, funnels: list[FunnelConfig]) -> pl.DataFrame:
    schema = dict.fromkeys(FUNNEL_COLUMNS, pl.Float64) | {
        "funnel": pl.String, "entry_node": pl.String, "complete_node": pl.String, "interrupt_node": pl.String,
        "sessions_entry": pl.Int64, "sessions_completed_without_entry": pl.Int64,
    }  # fmt: skip
    return pl.DataFrame([funnel_row(runs, f) for f in funnels], schema=schema, orient="row").select(FUNNEL_COLUMNS)
