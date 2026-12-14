"""Validación del score de intención fuera de muestra (`intent_validation`, spec 04 §9.1).

Los modelos se ajustan con las sesiones que empiezan antes de `cutoff` (inicio del último 20 % de días de la ventana) y
se evalúan en las posteriores: AUC del score para separar las sesiones que llegan a la meta. Un score por sesión y
`scope` (D2 de la tanda 04), siempre con pasos anteriores a la meta:

- `first_step`: el del primer paso.
- `pre_funnel` (principal): el máximo antes del primer paso estructural.
- `pre_goal` (referencia): el máximo antes de la meta; incluye los pasos del embudo.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta

import polars as pl

from ja.stats import auc_from_scores

SESSION_KEY = ["user_id", "session_id"]
TEST_ONE_IN = 5  # 20 % de los días
MODELS = {"page": "intent_score_page", "path": "intent_score"}
NOTES = {
    "first_step": "",
    "pre_funnel": "Main scope: steps before the first funnel or other structural page",
    "pre_goal": "Reference only: includes funnel steps, which almost guarantee the goal",
}
VALIDATION_SCHEMA = {
    "scope": pl.String, "model": pl.String, "train_sessions": pl.Int64, "test_sessions": pl.Int64,
    "cutoff": pl.Datetime("us"), "auc_in_sample": pl.Float64, "auc_out_of_sample": pl.Float64, "note": pl.String,
}  # fmt: skip


def cutoff_of(first_day: date, last_day: date) -> datetime:
    """Inicio del último 20 % de días (hacia arriba) entre `first_day` y `last_day`, incluidos."""
    days = (last_day - first_day).days + 1
    test_days = -(-days // TEST_ONE_IN)
    return datetime.combine(last_day - timedelta(days=test_days - 1), datetime.min.time())


def session_intent(scored: pl.DataFrame) -> pl.DataFrame:
    """Por sesión: columnas `<scope>__<modelo>` con su score (nulo si el corte no tiene pasos puntuados)."""
    pre_goal = ~pl.col("is_goal_step") & ~pl.col("after_goal")
    steps = {"first_step": pre_goal & (pl.col("step_position") == 1), "pre_funnel": pl.col("before_funnel"),
             "pre_goal": pre_goal}  # fmt: skip
    return scored.group_by(SESSION_KEY).agg(
        pl.col(column).filter(where).max().alias(f"{scope}__{model}")
        for scope, where in steps.items()
        for model, column in MODELS.items()
    )


def intent_validation(scored: pl.DataFrame, sessions: pl.DataFrame, cutoff: datetime) -> pl.DataFrame:
    """`scored`: `events_scored` de toda la ventana con los modelos ajustados **solo** con lo anterior a `cutoff`."""
    labels = sessions.select(*SESSION_KEY, "session_start", (pl.col("achieved_primary_goal") == 1).alias("label"))
    table = session_intent(scored).join(labels, on=SESSION_KEY)
    rows: list[dict[str, object]] = []
    for scope, note in NOTES.items():
        for model in MODELS:
            part = table.drop_nulls(f"{scope}__{model}").select(
                pl.col(f"{scope}__{model}").alias("score"), "label", "session_start"
            )
            train, test = (part.filter(side) for side in (_before(cutoff), ~_before(cutoff)))
            rows.append(
                {"scope": scope, "model": model, "train_sessions": train.height, "test_sessions": test.height,
                 "cutoff": cutoff, "auc_in_sample": _auc(train), "auc_out_of_sample": _auc(test), "note": note}
            )  # fmt: skip
    return pl.DataFrame(rows, schema=VALIDATION_SCHEMA, orient="row")


def _before(cutoff: datetime) -> pl.Expr:
    return pl.col("session_start") < cutoff


def _auc(part: pl.DataFrame) -> float | None:
    """Nulo si falta alguno de los dos grupos (nadie llega, o llegan todos)."""
    value = auc_from_scores(part["score"].to_list(), part["label"].to_list())
    return None if math.isnan(value) else value
