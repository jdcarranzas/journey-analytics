"""Vistas del marco por grupo (spec 06 §4, D2 de la tanda 07): `framework_summary` y `framework_returns`.

Sobre las sesiones de la ventana del grupo. Cada tasa con su Wilson 95 %; `low_confidence` si su base queda bajo
`min_segment_sessions`.

`framework_summary` (formato largo, una fila por vista y categoría; las categorías van siempre, también en 0):

| `view` | categorías | `sessions` / `base_sessions` |
|---|---|---|
| `in_framework` | `in_framework` | sesiones en el marco / sesiones del grupo |
| `journey_type` | los 5 tipos | sesiones del tipo / sesiones en el marco |
| `consumer_state` | `start_state`, los de `states`, `next_action_state` | sesiones en el estado / en el marco |
| `assist_mode` | `content`, `assistant`, `hybrid`, `none` | sesiones en el modo / en el marco |
| `next_action_by_entry_stage` | las etapas de la escalera | llegan a la acción siguiente / entran por la etapa |
| `next_action_by_assist_mode` | los 4 modos | llegan a la acción siguiente / sesiones en el modo |
| `return_by_assist_mode` | los 4 modos | vuelven / sesiones en el modo sin censura |

"Vuelven" usa la primera meta `return` de la config (`returned__<meta>`) o, sin ella, `returned_30d`.

`framework_returns` ("¿llegan más lejos cuando vuelven?"): usuarios con más de una visita del marco en el grupo cuya
primera visita no llegó a la acción siguiente (`users`), y cuántos alcanzan en una visita posterior un estado más
lejano (`users_further`). Los estados se ordenan `start_state` < `states` (en el orden de la config) <
`next_action_state`.
"""

from __future__ import annotations

import math

import polars as pl

from ja.config.models import FrameworkConfig, JourneyConfig
from ja.framework.types import TYPES
from ja.stats import wilson

DECIMALS = 10
MODES = ("content", "assistant", "hybrid", "none")
SUMMARY_COLUMNS = ["view", "category", "sessions", "base_sessions", "share", "ci_low", "ci_high", "low_confidence"]
RETURNS_COLUMNS = ["users", "users_further", "share", "ci_low", "ci_high", "low_confidence"]


def _rate(k: int, n: int) -> tuple[float | None, float | None, float | None]:
    if n == 0:
        return None, None, None
    low, high = wilson(k, n)
    return k / n, None if math.isnan(low) else round(low, DECIMALS), None if math.isnan(high) else round(high, DECIMALS)


def states_in_order(fw: FrameworkConfig) -> list[str]:
    return list(dict.fromkeys([fw.start_state, *fw.states, fw.next_action_state]))


def return_column(config: JourneyConfig) -> str:
    goal = next((g for g in config.goals if g.type == "return"), None)
    return f"returned__{goal.name}" if goal is not None else "returned_30d"


def framework_summary(sessions: pl.DataFrame, config: JourneyConfig) -> pl.DataFrame:
    fw = config.framework
    assert fw is not None
    floor = config.thresholds.min_segment_sessions
    inside = sessions.filter(pl.col("journey_type").is_not_null())
    returns = return_column(config)
    rows: list[list[object]] = []

    def add(view: str, category: str, k: int, n: int) -> None:
        rows.append([view, category, k, n, *_rate(k, n), n < floor])

    def count(frame: pl.DataFrame, column: str, value: str) -> int:
        return frame.filter(pl.col(column) == value).height

    add("in_framework", "in_framework", inside.height, sessions.height)
    for view, column, categories in (
        ("journey_type", "journey_type", TYPES),
        ("consumer_state", "consumer_state", states_in_order(fw)),
        ("assist_mode", "assist_mode", MODES),
    ):
        for category in categories:
            add(view, category, count(inside, column, category), inside.height)
    for stage in fw.stages:
        entered = inside.filter(pl.col("entry_stage") == stage)
        add("next_action_by_entry_stage", stage, int(entered["reached_next_action"].sum()), entered.height)
    for mode in MODES:
        in_mode = inside.filter(pl.col("assist_mode") == mode)
        add("next_action_by_assist_mode", mode, int(in_mode["reached_next_action"].sum()), in_mode.height)
        observed = in_mode.filter(pl.col(returns).is_not_null())
        add("return_by_assist_mode", mode, int(observed[returns].sum()), observed.height)
    schema = dict(
        zip(SUMMARY_COLUMNS, [pl.String, pl.String, pl.Int64, pl.Int64, *[pl.Float64] * 3, pl.Boolean], strict=True)
    )
    return pl.DataFrame(rows, schema=schema, orient="row")


def framework_returns(sessions: pl.DataFrame, config: JourneyConfig) -> pl.DataFrame:
    fw = config.framework
    assert fw is not None
    rank = {state: i for i, state in enumerate(states_in_order(fw))}
    visits = (
        sessions.filter(pl.col("journey_type").is_not_null())
        .select("user_id", "session_start", "session_id", "consumer_state", "reached_next_action")
        .with_columns(rank=pl.col("consumer_state").replace_strict(rank, return_dtype=pl.Int64))
        .sort("user_id", "session_start", "session_id")
        .group_by("user_id", maintain_order=True)
        .agg(
            visits=pl.len(),
            first_reached=pl.col("reached_next_action").first(),
            first_rank=pl.col("rank").first(),
            later_rank=pl.col("rank").slice(1).max(),
        )
        .filter((pl.col("visits") > 1) & (pl.col("first_reached") == 0))
    )
    users = visits.height
    further = visits.filter(pl.col("later_rank") > pl.col("first_rank")).height
    row = [users, further, *_rate(further, users), users < config.thresholds.min_segment_sessions]
    schema = dict(zip(RETURNS_COLUMNS, [pl.Int64, pl.Int64, *[pl.Float64] * 3, pl.Boolean], strict=True))
    return pl.DataFrame([row], schema=schema, orient="row")
