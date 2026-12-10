"""Tabla `sessions` (spec 01 §5): una fila por sesión del journey."""

from __future__ import annotations

from datetime import datetime

import polars as pl

from ja.builder.visits import RETURN_DAYS, VisitContext, build_visits
from ja.config import Journey

SESSION_KEY = ["user_id", "session_id"]
PATH_SEPARATOR = " › "


def _step_metrics(runs: pl.DataFrame) -> pl.DataFrame:
    has_dwell = pl.col("dwell_run").is_not_null().any()
    return runs.group_by(SESSION_KEY, maintain_order=True).agg(
        pl.len().cast(pl.Int64).alias("n_steps"),
        pl.col("state").n_unique().cast(pl.Int64).alias("n_distinct_states"),
        pl.col("is_revisit").sum().cast(pl.Int64).alias("n_revisits"),
        pl.col("is_pingpong").sum().cast(pl.Int64).alias("n_pingpong"),
        pl.col("hits_in_run").sum().cast(pl.Int64).alias("n_hits"),
        pl.when(has_dwell).then(pl.col("dwell_run").sum()).otherwise(None).alias("total_dwell_secs"),
        pl.col("state").alias("path"),
        pl.col("state").first().alias("entry_state"),
        pl.col("state").last().alias("exit_state"),
    )


def _goal_columns(runs: pl.DataFrame, journey: Journey) -> pl.DataFrame:
    """Metas `reaches_node` (`outcome__`, `outcome__…__step`, `attempted__`) y flags de nodo."""
    exprs: list[pl.Expr] = []
    config = journey.config
    for goal in config.goals_of("reaches_node"):
        hit_goal = pl.col("state").is_in(goal.nodes)
        reached = hit_goal.any()
        exprs += [
            reached.cast(pl.Int8).alias(f"outcome__{goal.name}"),
            pl.col("run_idx").filter(hit_goal).min().alias(f"outcome__{goal.name}__step"),
            (pl.col("state").is_in(goal.attempt_nodes).any() & ~reached).cast(pl.Int8).alias(f"attempted__{goal.name}"),
        ]
    for flag, nodes in config.sessions.node_flags.items():
        exprs.append(pl.col("state").is_in(nodes).any().cast(pl.Int8).alias(flag))
    if not exprs:
        return runs.select(SESSION_KEY).unique()
    return runs.group_by(SESSION_KEY).agg(exprs)


def _primary_columns(journey: Journey) -> list[pl.Expr]:
    primary = journey.config.primary_goal()
    if primary is None:
        return [
            pl.lit(None, dtype=pl.Int8).alias("achieved_primary_goal"),
            pl.lit(None, dtype=pl.Int8).alias("attempted"),
        ]
    return [
        pl.col(f"outcome__{primary.name}").alias("achieved_primary_goal"),
        pl.col(f"attempted__{primary.name}").alias("attempted"),
    ]


def session_columns(journey: Journey) -> list[str]:
    """Orden de columnas de spec 01 §5.2."""
    config = journey.config
    goals = config.goals_of("reaches_node")
    returns = [f"returned_{n}d" for n in RETURN_DAYS] + [f"returned__{g.name}" for g in config.goals_of("return")]
    outcomes = [c for g in goals for c in (f"outcome__{g.name}", f"outcome__{g.name}__step", f"attempted__{g.name}")]
    return [
        "journey_id", "user_id", "session_id", "n_steps", "n_distinct_states", "n_revisits", "n_pingpong",
        "n_hits", "total_dwell_secs", "session_start", "session_end", "duration_secs", "is_single_step", "path",
        "path_str", "entry_state", "exit_state", "session_rank", "visit_type", "days_since_prev_session",
        "next_session_start", "days_to_next_session", *returns, *outcomes, "achieved_primary_goal", "attempted",
        "start_step", "pre_start_node", "steps_before_start", *config.sessions.node_flags,
        *config.segments.columns,
    ]  # fmt: skip


def build_sessions(
    events: pl.DataFrame, runs: pl.DataFrame, starts: pl.DataFrame, journey: Journey
) -> tuple[pl.DataFrame, pl.DataFrame, VisitContext]:
    """Une pasos (recortados al inicio) con la visita completa. Devuelve también todas las visitas."""
    visits, context = build_visits(events, journey, starts.select(SESSION_KEY))
    sessions = (
        _step_metrics(runs)
        .join(_goal_columns(runs, journey), on=SESSION_KEY, how="left")
        .join(starts, on=SESSION_KEY, how="left")
        .join(visits, on=SESSION_KEY, how="left")
        .with_columns(
            pl.lit(journey.config.journey_id).alias("journey_id"),
            (pl.col("n_steps") == 1).alias("is_single_step"),
            pl.col("path").list.join(PATH_SEPARATOR).alias("path_str"),
            (pl.col("start_step") - 1).alias("steps_before_start"),
            *_primary_columns(journey),
        )
        .sort(SESSION_KEY)
    )
    return sessions.select(session_columns(journey)), visits, context


def sessions_in_window(sessions: pl.DataFrame, window_days: int | None, data_end: datetime) -> pl.DataFrame:
    """Sesiones que **empiezan** en los últimos `window_days` días contados desde el último día con datos."""
    if window_days is None:
        return sessions
    first_day = data_end.date().toordinal() - window_days + 1
    start = datetime.fromordinal(first_day)
    return sessions.filter(pl.col("session_start") >= start)
