"""Scores por sesión (`session_scores`, spec 04 §9): resumen de `events_scored` por sesión.

- **Pre-meta**: pasos antes del primer paso de la meta (toda la sesión si no llega), como `session_friction`.
- **Descubrimiento**: pasos pre-meta en páginas de contenido (no estructurales), también los que vienen después de
  entrar al embudo.
- **Antes del embudo**: pasos antes del primer paso estructural (`before_funnel`).

Las llegadas y la fricción vienen de `session_friction`: no se recalculan.
"""

from __future__ import annotations

import polars as pl

SESSION_KEY = ["user_id", "session_id"]
SESSION_SCORE_COLUMNS = [
    "session_start", "n_steps", "distinct_pages", "achieved", "max_intent_pre_goal", "high_intent_session",
    "max_intent_discovery", "max_intent_discovery_page", "max_intent_pre_funnel", "max_intent_pre_funnel_page",
    "avg_drop_off_risk_pre_goal", "arrivals", "session_friction_score", "arrivals_pre_goal", "max_engagement_score",
]  # fmt: skip


def session_scores(scored: pl.DataFrame, sessions: pl.DataFrame, friction: pl.DataFrame) -> pl.DataFrame:
    """Una fila por sesión de `sessions`. Sin meta primaria, las columnas de intención y pre-meta quedan nulas."""
    pre_goal = ~pl.col("is_goal_step") & ~pl.col("after_goal")
    discovery = pre_goal & ~pl.col("is_structural")
    steps = scored.sort([*SESSION_KEY, "step_position"]).group_by(SESSION_KEY)
    summary = steps.agg(
        pl.col("intent_score").filter(pre_goal).max().alias("max_intent_pre_goal"),
        pl.col("high_intent_flag").filter(pre_goal).max().alias("high_intent_session"),
        *_best(discovery, "max_intent_discovery"),
        *_best(pl.col("before_funnel"), "max_intent_pre_funnel"),
        pl.col("drop_off_risk").filter(pre_goal).mean().round(10).alias("avg_drop_off_risk_pre_goal"),
        pl.col("engagement_score").max().alias("max_engagement_score"),
    )
    own = sessions.select(
        *SESSION_KEY, "session_start", "n_steps", pl.col("n_distinct_states").alias("distinct_pages"),
        pl.col("achieved_primary_goal").alias("achieved"),
    )  # fmt: skip
    reused = friction.select(
        *SESSION_KEY, "arrivals", "session_friction_score", pl.col("pre_goal_arrivals").alias("arrivals_pre_goal")
    )
    return (
        own.join(summary, on=SESSION_KEY, how="left")
        .join(reused, on=SESSION_KEY, how="left")
        .sort(SESSION_KEY)
        .select([*SESSION_KEY, *SESSION_SCORE_COLUMNS])
    )


def _best(where: pl.Expr, name: str) -> list[pl.Expr]:
    """Mayor `intent_score` entre los pasos de `where`, y su página (la primera visitada si hay empate)."""
    score = pl.col("intent_score").filter(where & pl.col("intent_score").is_not_null())
    page = pl.col("state").filter(where & pl.col("intent_score").is_not_null())
    return [score.max().alias(name), page.get(score.arg_max(), null_on_oob=True).alias(f"{name}_page")]
