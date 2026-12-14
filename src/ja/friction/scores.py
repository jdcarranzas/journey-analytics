"""Scores por paso (`events_scored`, spec 04 §9). Los modelos son los de `ALL` (D7): comparables entre sesiones.

- **Intención** (solo con meta primaria): `intent_score` = `p_goal` del Markov con memoria para (página previa, página).
  `intent_path_level` dice si salió del par o del backoff; `intent_score_page` = `p_goal` de primer orden.
- **Riesgos**, sobre todas las visitas: probabilidad de que el movimiento siguiente sea salir del sitio
  (`drop_off_risk`) o volver a una página ya vista (`friction_risk`), dado (página previa, página), con el backoff de
  `min_path_visits`.
- `engagement_score` = pasos adicionales esperados (Markov con memoria); `continuation_prob` = la tasa de
  `engagement_by_position` para esta página en esta posición.
"""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from ja.friction.markov import SESSION_KEY, Terminals
from ja.friction.markov_path import PathModel

HIGH_INTENT = 2.0  # veces la tasa base de meta
BAND_LOW, BAND_HIGH = 0.8, 1.2  # veces la fricción de la página de contenido típica
PAIR = ["prev_run_state", "state"]
SCORE_COLUMNS = [
    "run_start_ts", "state", "prev_state", "step_position", "intent_score", "intent_score_page", "intent_path_level",
    "high_intent_flag", "drop_off_risk", "friction_risk", "friction_risk_band", "engagement_score",
    "continuation_prob", "is_revisit", "is_bounce_back", "is_backtrack_next", "is_goal_step", "is_structural",
    "after_goal", "before_funnel",
]  # fmt: skip


@dataclass(frozen=True)
class ScoreModels:
    """Lo que se ajusta en `ALL` y luego se aplica paso a paso."""

    path: PathModel
    pages: pl.DataFrame  # `page_absorption`: `p_goal` de primer orden
    positions: pl.DataFrame  # `engagement_by_position`
    terminals: Terminals
    base_goal: float | None  # tasa observada de meta
    base_friction: float | None  # la de la página de contenido típica (JA-19)
    min_visits: int


def events_scored(
    runs: pl.DataFrame, models: ScoreModels, goal_nodes: list[str] | None, structural: list[str]
) -> pl.DataFrame:
    """Una fila por paso de `runs`. `goal_nodes` es None sin meta primaria."""
    following = pl.col("is_revisit").shift(-1).over(SESSION_KEY, order_by="run_idx").fill_null(False)
    steps = runs.with_columns(following.alias("is_backtrack_next"), *_flags(goal_nodes, structural))
    scored = _with_intent(steps, models)
    scored = _with_risk(scored, "is_exit_run", "drop_off_risk", steps, models.min_visits)
    # al primer paso no se llega desde otra página y no hay a dónde volver: riesgo 0 y fuera del backoff
    arrived = steps.filter(pl.col("run_idx") > 1)
    scored = _with_risk(scored, "is_backtrack_next", "friction_risk", arrived, models.min_visits)
    positions = models.positions.select("state", pl.col("position").alias("run_idx"), "continuation_rate")
    return (
        scored.join(positions, on=["state", "run_idx"], how="left")
        .with_columns(pl.when(pl.col("run_idx") == 1).then(0.0).otherwise("friction_risk").alias("friction_risk"))
        .with_columns(
            _band(models.base_friction).alias("friction_risk_band"),
            _high(models.base_goal).alias("high_intent_flag"),
            pl.col("prev_run_state").alias("prev_state"),
            pl.col("run_idx").alias("step_position"),
            pl.col("is_pingpong").alias("is_bounce_back"),
            pl.col("continuation_rate").alias("continuation_prob"),
        )
        .sort([*SESSION_KEY, "run_idx"])
        .select([*SESSION_KEY, *SCORE_COLUMNS])
    )


def _flags(goal_nodes: list[str] | None, structural: list[str]) -> list[pl.Expr]:
    is_structural = pl.col("state").is_in(structural)
    if goal_nodes is None:
        no_goal = pl.lit(None, dtype=pl.Boolean)
        return [is_structural.alias("is_structural"), *(no_goal.alias(c) for c in _GOAL_FLAGS)]
    is_goal = pl.col("state").is_in(goal_nodes)
    goal_at = pl.col("run_idx").filter(is_goal).min().over(SESSION_KEY)
    funnel_at = pl.col("run_idx").filter(is_structural).min().over(SESSION_KEY)
    return [
        is_structural.alias("is_structural"),
        is_goal.alias("is_goal_step"),
        (pl.col("run_idx") > goal_at).fill_null(False).alias("after_goal"),
        (pl.col("run_idx") < funnel_at).fill_null(True).alias("before_funnel"),
    ]


_GOAL_FLAGS = ("is_goal_step", "after_goal", "before_funnel")


def _with_intent(steps: pl.DataFrame, models: ScoreModels) -> pl.DataFrame:
    """Valor del par si se observó en la cadena; si no, el backoff de la página; en un terminal, 1 o 0."""
    pairs = models.path.pairs.select(
        pl.col("prev_state").alias("prev_run_state"), "state", "level", pl.col("p_goal").alias("_pair_goal"),
        pl.col("expected_steps").alias("_pair_steps"),
    )  # fmt: skip
    backoff = models.path.pages.select(
        "state", pl.col("p_goal").alias("_page_goal"), pl.col("expected_steps").alias("_page_steps")
    )
    # incluye los terminales, con probabilidad 1 (la meta) o 0
    first_order = models.pages.select("state", pl.col("p_goal").alias("intent_score_page"))
    terminal = pl.col("state").is_in(list(models.terminals.by_node))
    level = pl.coalesce("level", pl.when(pl.col("_page_steps").is_not_null()).then(pl.lit("backoff")))
    has_goal = pl.lit(models.terminals.goal is not None)
    return (
        steps.join(pairs, on=PAIR, how="left")
        .join(backoff, on="state", how="left")
        .join(first_order, on="state", how="left")
        .with_columns(
            pl.when(terminal)
            .then("intent_score_page")
            .otherwise(pl.coalesce("_pair_goal", "_page_goal"))
            .alias("intent_score"),
            pl.when(has_goal).then(level).alias("intent_path_level"),
            (pl.coalesce("_pair_steps", "_page_steps") - 1).alias("engagement_score"),
        )
    )


def _with_risk(scored: pl.DataFrame, flag: str, name: str, visits: pl.DataFrame, min_visits: int) -> pl.DataFrame:
    """P(`flag` | página previa, página) desde `visits`; con menos de `min_visits` visitas, P(`flag` | página)."""
    by_pair = visits.group_by(PAIR).agg(pl.col(flag).mean().alias("_pair"), pl.len().alias("_n"))
    by_page = visits.group_by("state").agg(pl.col(flag).mean().alias("_page"))
    enough = by_pair.filter(pl.col("_n") >= min_visits).drop("_n")
    return (
        scored.join(enough, on=PAIR, how="left")
        .join(by_page, on="state", how="left")
        .with_columns(pl.coalesce("_pair", "_page").alias(name))
        .drop("_pair", "_page")
    )


def _band(base: float | None) -> pl.Expr:
    if not base:
        return pl.lit(None, dtype=pl.String)
    risk = pl.col("friction_risk")
    return (
        pl.when(risk < BAND_LOW * base)
        .then(pl.lit("Low"))
        .when(risk > BAND_HIGH * base)
        .then(pl.lit("High"))
        .otherwise(pl.lit("Medium"))
    )


def _high(base: float | None) -> pl.Expr:
    if base is None:
        return pl.lit(None, dtype=pl.Boolean)
    return (pl.col("intent_score") >= HIGH_INTENT * base) & (base > 0)
