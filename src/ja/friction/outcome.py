"""El resultado por grupo (`outcome_summary`, spec 04 §1.1): la tasa de meta y la de sesiones de más de una página.

Es el KPI común de la página de Friction (spec 07 §4.1): con meta, la tasa de meta primaria; sin meta, cuántas
sesiones pasan de la primera página. Cada tasa con su Wilson 95 % (principio 3 de la spec 00).

- `goal_sessions`: sesiones del grupo con `achieved_primary_goal`; nulas (con su tasa e IC) sin meta primaria.
- `multipage_sessions`: sesiones con 2 o más pasos; `multipage_rate` = S(2) = 1 − `left_after_first_page`.
"""

from __future__ import annotations

import math

import polars as pl

from ja.stats import wilson

DECIMALS = 10  # sqrt de Wilson: igual en Windows y Linux
OUTCOME_COLUMNS = [
    "sessions", "goal_sessions", "goal_rate", "goal_ci_low", "goal_ci_high", "multipage_sessions", "multipage_rate",
    "multipage_ci_low", "multipage_ci_high",
]  # fmt: skip


def _rate(k: int | None, n: int) -> tuple[float | None, float | None, float | None]:
    if k is None or n == 0:
        return None, None, None
    low, high = wilson(k, n)
    return k / n, None if math.isnan(low) else round(low, DECIMALS), None if math.isnan(high) else round(high, DECIMALS)


def outcome_summary(sessions: pl.DataFrame, has_goal: bool) -> pl.DataFrame:
    n = sessions.height
    goal = int(sessions["achieved_primary_goal"].sum()) if has_goal else None
    multi = int((sessions["n_steps"] >= 2).sum())
    row = [n, goal, *_rate(goal, n), multi, *_rate(multi, n)]
    schema = {c: pl.Int64 if c.endswith("sessions") else pl.Float64 for c in OUTCOME_COLUMNS}
    return pl.DataFrame([row], schema=schema, orient="row")
