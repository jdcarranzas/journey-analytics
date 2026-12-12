"""¿Volver cuesta algo? y lectura de la fricción (`step_metrics` III, spec 04 §3.1–§3.2).

Por página de contenido, entre sus llegadas que **siguen explorando contenido** (el paso siguiente existe y no es
estructural), se comparan las que vuelven a una página ya vista con las que avanzan a contenido nuevo:

- `remaining_steps_*`: pasos de la sesión después de la llegada (`n_steps − run_idx`); `friction_cost_steps` = volver −
  avanzar, con IC de Welch.
- Con meta primaria: `goal_rate_*` = la sesión llega a la meta **después** de la llegada; las llegadas que ocurren
  con la meta ya alcanzada no entran. `friction_cost_pts` = volver − avanzar en puntos (×100), con IC de Newcombe.

Significativo = el IC 95 % excluye 0. Un costo es una diferencia significativa **negativa** (volver va con menos meta o
con sesiones más cortas).
"""

from __future__ import annotations

import math

import polars as pl

from ja.stats import newcombe_diff, welch_diff

SESSION_KEY = ["user_id", "session_id"]
MIN_COST_PTS = 2.0
MIN_COST_STEPS = 0.5
COST_COLUMNS = [
    "state", "backtracked_sessions", "content_sessions", "goal_rate_backtracked", "goal_rate_content",
    "friction_cost_pts", "friction_cost_pts_ci_low", "friction_cost_pts_ci_high", "remaining_steps_backtracked",
    "remaining_steps_content", "friction_cost_steps", "friction_cost_steps_ci_low", "friction_cost_steps_ci_high",
]  # fmt: skip


def _none(x: float) -> float | None:
    return None if math.isnan(x) else x


def _goal_columns(goal: str | None) -> list[pl.Expr]:
    if goal is None:
        return [pl.lit(None, dtype=pl.Boolean).alias("goal_after")]
    step = pl.col(f"outcome__{goal}__step")
    return [step.is_not_null().alias("goal_after"), step.alias("_goal_step")]


def exploring_arrivals(
    arr: pl.DataFrame, sessions: pl.DataFrame, structural: list[str], goal: str | None
) -> pl.DataFrame:
    """Llegadas a páginas de contenido cuyo paso siguiente es contenido, con `remaining` y `goal_after`."""
    cols = ["n_steps"] + ([f"outcome__{goal}__step"] if goal else [])
    out = (
        arr.filter(
            ~pl.col("state").is_in(structural)
            & pl.col("next_state").is_not_null()
            & ~pl.col("next_state").is_in(structural)
        )
        .join(sessions.select([*SESSION_KEY, *cols]), on=SESSION_KEY)
        .with_columns((pl.col("n_steps") - pl.col("run_idx")).alias("remaining"), *_goal_columns(goal))
    )
    if goal is not None:  # con la meta ya alcanzada, la llegada no puede ir "con más o menos meta"
        out = out.filter(pl.col("_goal_step").is_null() | (pl.col("_goal_step") > pl.col("run_idx")))
    return out


def page_cost(explore: pl.DataFrame, has_goal: bool) -> pl.DataFrame:
    rows: list[dict[str, object]] = []
    for (state,), part in explore.sort("state").group_by("state", maintain_order=True):
        back, fwd = part.filter(pl.col("backtrack")), part.filter(~pl.col("backtrack"))
        steps = welch_diff(back["remaining"].cast(pl.Float64).to_list(), fwd["remaining"].cast(pl.Float64).to_list())
        row: dict[str, object] = {
            "state": state,
            "backtracked_sessions": back.select(SESSION_KEY).n_unique(),
            "content_sessions": fwd.select(SESSION_KEY).n_unique(),
            "remaining_steps_backtracked": back["remaining"].mean(),
            "remaining_steps_content": fwd["remaining"].mean(),
            "friction_cost_steps": _none(steps[0]),
            "friction_cost_steps_ci_low": _none(steps[1]),
            "friction_cost_steps_ci_high": _none(steps[2]),
        }
        if has_goal:
            xb, xf = int(back["goal_after"].sum()), int(fwd["goal_after"].sum())
            pts = newcombe_diff(xb, back.height, xf, fwd.height)
            row |= {
                "goal_rate_backtracked": xb / back.height if back.height else None,
                "goal_rate_content": xf / fwd.height if fwd.height else None,
                "friction_cost_pts": _none(100 * pts[0]),
                "friction_cost_pts_ci_low": _none(100 * pts[1]),
                "friction_cost_pts_ci_high": _none(100 * pts[2]),
            }
        rows.append(row)
    schema = dict.fromkeys(COST_COLUMNS, pl.Float64) | {
        "state": pl.String, "backtracked_sessions": pl.Int64, "content_sessions": pl.Int64,
    }  # fmt: skip
    return pl.DataFrame(rows, schema=schema, orient="row").select(COST_COLUMNS)


def _float(x: object) -> float | None:
    return x if isinstance(x, float) else None


def _cost(value: object, ci_high: object, minimum: float) -> tuple[bool, bool]:
    """(costo significativo: todo el IC bajo 0, y llega a `minimum`)."""
    v, hi = _float(value), _float(ci_high)
    significant = v is not None and hi is not None and hi < 0
    return significant, significant and v is not None and -v >= minimum


def friction_reading(row: dict[str, object], min_sessions: int) -> str:
    """Spec 04 §3.2. El costo solo se mira en páginas `above`: ahí decide entre fricción y exploración."""
    if row["is_structural"]:
        return "structural"
    tier = row["friction_tier"]
    if tier != "above":
        return "low" if tier == "below" else "typical"
    sizes = (row["backtracked_sessions"], row["content_sessions"])
    if any(not isinstance(n, int) or n < min_sessions for n in sizes):
        return "insufficient"
    pts = _cost(row["friction_cost_pts"], row["friction_cost_pts_ci_high"], MIN_COST_PTS)
    steps = _cost(row["friction_cost_steps"], row["friction_cost_steps_ci_high"], MIN_COST_STEPS)
    if not (pts[0] or steps[0]):
        return "navigation"
    return "friction" if pts[1] or steps[1] else "friction_small"
