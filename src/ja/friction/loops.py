"""Fricción por sesión y loops (spec 04 §3.3), sobre los pasos colapsados (`runs`).

- `session_friction` (una fila por sesión de la ventana): `arrivals` (pasos con `run_idx > 1`), `backtracks` (llegadas
  cuyo paso siguiente es una página ya vista) y `session_friction_score` = backtracks ÷ llegadas (nulo en sesiones de un
  paso). Con meta primaria, lo mismo con las llegadas **antes** de la meta (`run_idx` < paso de la meta; si la sesión
  no llega, toda la sesión): `pre_goal_friction_score`. `has_pingpong`: algún A → B → A.
- `loops` (por grupo): cada paso con `is_pingpong` es un loop A → B → A con `returns_to` = A (el paso) y `via` = B (el
  anterior). `loops` cuenta pasos, `sessions` sesiones distintas, `share_of_sessions` = sesiones ÷ sesiones del grupo.
"""

from __future__ import annotations

import polars as pl

from ja.friction.friction import SESSION_KEY

SESSION_COLUMNS = [
    "user_id", "session_id", "arrivals", "backtracks", "session_friction_score", "pre_goal_arrivals",
    "pre_goal_backtracks", "pre_goal_friction_score", "has_pingpong",
]  # fmt: skip
LOOP_COLUMNS = ["returns_to", "via", "via_is_structural", "loops", "sessions", "share_of_sessions"]


def session_friction(runs: pl.DataFrame, sessions: pl.DataFrame, goal: str | None) -> pl.DataFrame:
    next_revisit = pl.col("is_revisit").shift(-1).over(SESSION_KEY, order_by="run_idx").fill_null(False)
    steps = runs.with_columns(next_revisit.alias("_back"), (pl.col("run_idx") > 1).alias("_arrival"))
    if goal is not None:
        step = sessions.select([*SESSION_KEY, pl.col(f"outcome__{goal}__step").alias("_goal")])
        steps = steps.join(step, on=SESSION_KEY, how="left")
        before = pl.col("_goal").is_null() | (pl.col("run_idx") < pl.col("_goal"))
    else:
        before = pl.lit(None, dtype=pl.Boolean)
    pre = pl.col("_arrival") & before
    out = steps.group_by(SESSION_KEY).agg(
        pl.col("_arrival").sum().cast(pl.Int64).alias("arrivals"),
        (pl.col("_arrival") & pl.col("_back")).sum().cast(pl.Int64).alias("backtracks"),
        pre.sum().cast(pl.Int64).alias("pre_goal_arrivals"),
        (pre & pl.col("_back")).sum().cast(pl.Int64).alias("pre_goal_backtracks"),
        pl.col("is_pingpong").any().alias("has_pingpong"),
    )
    if goal is None:
        out = out.with_columns(
            pl.lit(None, dtype=pl.Int64).alias(c) for c in ("pre_goal_arrivals", "pre_goal_backtracks")
        )
    return (
        out.with_columns(
            _ratio("backtracks", "arrivals").alias("session_friction_score"),
            _ratio("pre_goal_backtracks", "pre_goal_arrivals").alias("pre_goal_friction_score"),
        )
        .select(SESSION_COLUMNS)
        .sort(SESSION_KEY)
    )


def _ratio(num: str, den: str) -> pl.Expr:
    """num ÷ den; nulo sin llegadas (sesión de un paso)."""
    return pl.when(pl.col(den) > 0).then(pl.col(num) / pl.col(den))


def loops(runs: pl.DataFrame, n_sessions: int, structural: list[str]) -> pl.DataFrame:
    return (
        runs.filter(pl.col("is_pingpong"))
        .group_by(pl.col("state").alias("returns_to"), pl.col("prev_run_state").alias("via"))
        .agg(pl.len().cast(pl.Int64).alias("loops"), pl.struct(SESSION_KEY).n_unique().cast(pl.Int64).alias("sessions"))
        .with_columns(
            pl.col("via").is_in(structural).alias("via_is_structural"),
            (pl.col("sessions") / n_sessions).alias("share_of_sessions"),
        )
        .sort(["loops", "sessions", "returns_to", "via"], descending=[True, True, False, False])
        .select(LOOP_COLUMNS)
    )


def pingpong_share(friction: pl.DataFrame) -> tuple[int, float | None]:
    """(sesiones multipágina, fracción de ellas con al menos un A → B → A)."""
    multi = friction.filter(pl.col("arrivals") > 0)
    return multi.height, (float(multi["has_pingpong"].mean()) if multi.height else None)  # type: ignore[arg-type]
