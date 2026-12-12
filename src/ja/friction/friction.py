"""Fricción: volver en vez de avanzar (`step_metrics` II y `friction_pairs`, spec 04 §3).

Sobre los pasos colapsados (`runs`). Una **llegada** a B es un paso con `run_idx > 1` (viene de otra página, el origen A
= `prev_run_state`). Su paso siguiente decide uno de tres resultados, que suman 1:

- **backtrack**: va a una página ya vista en la sesión (`is_revisit` del paso siguiente). Se divide en `bounce_back`
  (vuelve exactamente a A: `is_pingpong` del paso siguiente) y `other_backtrack`.
- **exit**: no hay paso siguiente.
- **forward**: va a una página nueva.

`quick_bounce`: rebote a A en menos de `QUICK_SECS` (entre el inicio de la llegada y el del paso siguiente).
"""

from __future__ import annotations

import math

import polars as pl

from ja.stats import wilson

SESSION_KEY = ["user_id", "session_id"]
QUICK_SECS = 10
FRICTION_COLUMNS = [
    "state", "arrivals", "friction_score", "friction_ci_low", "friction_ci_high", "bounce_back_rate",
    "other_backtrack_rate", "exit_after_arrival_rate", "forward_rate", "quick_bounce_rate", "base_friction",
    "base_quick_bounce", "base_exit_after_arrival", "friction_tier", "leave_on_arrival", "quick_bounce_back",
]  # fmt: skip
PAIR_COLUMNS = [
    "from_state", "state", "arrivals", "bounces", "bounce_back_rate", "baseline_arrivals", "p_back_baseline",
    "bounce_lift",
]  # fmt: skip


def arrivals(runs: pl.DataFrame) -> pl.DataFrame:
    """Una fila por llegada: `from_state`, `state`, `next_state` y banderas `backtrack`, `bounce`, `exit`, `quick`."""

    def following(column: str) -> pl.Expr:
        return pl.col(column).shift(-1).over(SESSION_KEY, order_by="run_idx")

    nxt = runs.with_columns(
        following("state").alias("_next"),
        following("is_revisit").alias("_next_revisit"),
        following("run_start_ts").alias("_next_ts"),
    )
    secs = (pl.col("_next_ts") - pl.col("run_start_ts")).dt.total_milliseconds() / 1000
    bounce = (pl.col("_next") == pl.col("prev_run_state")).fill_null(False)
    return nxt.filter(pl.col("run_idx") > 1).select(
        *SESSION_KEY,
        "run_idx",
        pl.col("prev_run_state").alias("from_state"),
        "state",
        pl.col("_next").alias("next_state"),
        pl.col("_next_revisit").fill_null(False).alias("backtrack"),
        bounce.alias("bounce"),
        pl.col("_next").is_null().alias("exit"),
        (bounce & (secs < QUICK_SECS)).alias("quick"),
    )


def _over(successes: int, n: int, base: float | None, structural: bool) -> bool:
    """Etiqueta corta (D1): todo el intervalo de Wilson sobre la referencia de contenido; solo páginas de contenido."""
    return not structural and base is not None and wilson(successes, n)[0] > base


def _tier(lo: float, hi: float, base: float | None) -> str:
    if base is None or math.isnan(lo):
        return "typical"
    return "above" if lo > base else "below" if hi < base else "typical"


def page_friction(arr: pl.DataFrame, structural: list[str]) -> pl.DataFrame:
    """Una fila por página con llegadas; la referencia junta todas las páginas de contenido (sin estructurales)."""
    content = arr.filter(~pl.col("state").is_in(structural))
    n_base = content.height

    def base_rate(flag: str) -> float | None:
        return int(content[flag].sum()) / n_base if n_base else None

    base_friction = base_rate("backtrack")
    pages = (
        arr.group_by("state")
        .agg(
            pl.len().cast(pl.Int64).alias("arrivals"),
            pl.col("backtrack").sum().cast(pl.Int64).alias("_backtracks"),
            pl.col("backtrack").mean().alias("friction_score"),
            pl.col("bounce").mean().alias("bounce_back_rate"),
            (pl.col("backtrack") & ~pl.col("bounce")).mean().alias("other_backtrack_rate"),
            pl.col("exit").mean().alias("exit_after_arrival_rate"),
            (~pl.col("backtrack") & ~pl.col("exit")).mean().alias("forward_rate"),
            pl.col("quick").mean().alias("quick_bounce_rate"),
            pl.col("exit").sum().cast(pl.Int64).alias("_exits"),
            pl.col("quick").sum().cast(pl.Int64).alias("_quick"),
        )
        .sort("state")
    )
    base_exit, base_quick = base_rate("exit"), base_rate("quick")
    labels = [
        (_over(e, n, base_exit, s in structural), _over(q, n, base_quick, s in structural))
        for s, n, e, q in pages.select("state", "arrivals", "_exits", "_quick").iter_rows()
    ]
    intervals = [wilson(b, n) for b, n in zip(pages["_backtracks"], pages["arrivals"], strict=True)]
    return pages.with_columns(
        pl.Series("friction_ci_low", [lo for lo, _ in intervals], dtype=pl.Float64),
        pl.Series("friction_ci_high", [hi for _, hi in intervals], dtype=pl.Float64),
        pl.lit(base_friction, dtype=pl.Float64).alias("base_friction"),
        pl.lit(base_quick, dtype=pl.Float64).alias("base_quick_bounce"),
        pl.lit(base_exit, dtype=pl.Float64).alias("base_exit_after_arrival"),
        pl.Series("friction_tier", [_tier(lo, hi, base_friction) for lo, hi in intervals], dtype=pl.String),
        pl.Series("leave_on_arrival", [a for a, _ in labels], dtype=pl.Boolean),
        pl.Series("quick_bounce_back", [b for _, b in labels], dtype=pl.Boolean),
    ).select(FRICTION_COLUMNS)


def friction_pairs(arr: pl.DataFrame) -> pl.DataFrame:
    """Par A → B: rebote a A frente a la base de las llegadas a B desde otro origen (spec 04 §3)."""
    pairs = arr.group_by("from_state", "state").agg(
        pl.len().cast(pl.Int64).alias("arrivals"), pl.col("bounce").sum().cast(pl.Int64).alias("bounces")
    )
    by_page = pairs.group_by("state").agg(pl.col("arrivals").sum().alias("_page_arrivals"))
    return (
        pairs.join(by_page, on="state")
        .join(_toward(arr), on=["from_state", "state"], how="left")
        .with_columns(
            (pl.col("_page_arrivals") - pl.col("arrivals")).alias("baseline_arrivals"),
            pl.col("_toward").fill_null(0),
        )
        .with_columns(
            (pl.col("bounces") / pl.col("arrivals")).alias("bounce_back_rate"),
            pl.when(pl.col("baseline_arrivals") > 0)
            .then(pl.col("_toward") / pl.col("baseline_arrivals"))
            .alias("p_back_baseline"),
        )
        .with_columns(
            pl.when(pl.col("p_back_baseline") > 0)
            .then(pl.col("bounce_back_rate") / pl.col("p_back_baseline"))
            .alias("bounce_lift")
        )
        .select(PAIR_COLUMNS)
        .sort("from_state", "state")
    )


def _toward(arr: pl.DataFrame) -> pl.DataFrame:
    """Por (A, B): llegadas a B desde un origen distinto de A cuyo paso siguiente es A."""
    return (
        arr.filter(pl.col("next_state").is_not_null() & (pl.col("next_state") != pl.col("from_state")))
        .group_by(pl.col("next_state").alias("from_state"), "state")
        .agg(pl.len().cast(pl.Int64).alias("_toward"))
    )
