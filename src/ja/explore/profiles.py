"""Sesiones y usuarios (`eda_session_profile`, `eda_user_profile`; spec 03 §3).

Sobre las sesiones **del journey** que empiezan en la ventana (`sessions` recortadas a `start_at`), no sobre todo el
tráfico de `eda_base`.

- `goal_status`: `achieved` (toca la meta primaria) / `attempted` (toca un nodo de intento sin llegar) / `not_achieved`.
  Nulo en journeys sin meta primaria `reaches_node` (engagement y educativo), igual que `achieved_goal`,
  `attempted_goal` y `hits_pre_funnel`.
- `hits_pre_funnel`: hits (desde el inicio de la sesión) antes del primer paso en un nodo del embudo de la meta primaria
  (`nodes`, `attempt_nodes`, `funnel_nodes` y las entradas de `funnels`). Si no llega al embudo, todos sus hits.
- Usuario **observable**: su primera visita en los datos (toda la historia, como `visit_type`) empieza al menos 30 días
  antes del fin de los datos. Solo los observables entran en las sesiones por usuario.
- Percentil 90 con interpolación lineal.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import polars as pl

from ja.config import Journey
from ja.explore.card import CardRow, of, pct

SESSION_KEY = ["user_id", "session_id"]
OBSERVABLE_DAYS = 30

SESSION_PROFILE_COLUMNS = [
    "journey_id", "user_id", "session_id", "session_start", "n_steps", "n_hits", "n_distinct_states", "duration_secs",
    "is_single_step", "visit_type", "entry_state", "exit_state", "achieved_goal", "attempted_goal", "goal_status",
    "hits_pre_funnel",
]  # fmt: skip
USER_PROFILE_COLUMNS = [
    "journey_id", "user_id", "sessions", "hits", "first_seen", "first_window_session", "last_window_session",
    "is_observable", "sessions_with_goal", "achieved_goal",
]  # fmt: skip


def funnel_nodes(journey: Journey) -> list[str]:
    """Nodos del embudo de la meta primaria (vacío si no hay meta primaria `reaches_node`)."""
    config = journey.config
    primary = config.primary_goal()
    if primary is None or primary.type != "reaches_node":
        return []
    nodes = {*primary.nodes, *primary.attempt_nodes, *primary.funnel_nodes}
    nodes.update(f.entry for f in config.funnels)
    return sorted(nodes)


def _pre_funnel(runs: pl.DataFrame, nodes: list[str]) -> pl.DataFrame:
    first = pl.col("run_idx").filter(pl.col("state").is_in(nodes)).min()
    before = pl.col("hits_in_run").filter(pl.col("run_idx") < first).sum()
    return runs.group_by(SESSION_KEY).agg(
        pl.when(first.is_null())
        .then(pl.col("hits_in_run").sum())
        .otherwise(before)
        .cast(pl.Int64)
        .alias("hits_pre_funnel")
    )


def build_session_profile(sessions: pl.DataFrame, runs: pl.DataFrame, journey: Journey) -> pl.DataFrame:
    """Una fila por sesión del journey en la ventana (`sessions` ya filtradas), con su estado de meta."""
    nodes = funnel_nodes(journey)
    profile = sessions.with_columns(
        pl.col("achieved_primary_goal").alias("achieved_goal"),
        pl.col("attempted").alias("attempted_goal"),
        pl.when(pl.col("achieved_primary_goal").is_null())
        .then(None)
        .when(pl.col("achieved_primary_goal") == 1)
        .then(pl.lit("achieved"))
        .when(pl.col("attempted") == 1)
        .then(pl.lit("attempted"))
        .otherwise(pl.lit("not_achieved"))
        .alias("goal_status"),
    )
    if nodes:
        window_runs = runs.join(sessions.select(SESSION_KEY), on=SESSION_KEY, how="semi")
        profile = profile.join(_pre_funnel(window_runs, nodes), on=SESSION_KEY, how="left")
    else:
        profile = profile.with_columns(pl.lit(None, dtype=pl.Int64).alias("hits_pre_funnel"))
    segments = list(journey.config.segments.columns)
    return profile.select([*SESSION_PROFILE_COLUMNS, *segments]).sort(SESSION_KEY)


def build_user_profile(
    profile: pl.DataFrame, events: pl.DataFrame, data_end: datetime, journey_id: str
) -> pl.DataFrame:
    """Una fila por usuario con sesiones del journey en la ventana."""
    first_seen = events.group_by("user_id").agg(pl.col("ts").min().alias("first_seen"))
    cutoff = data_end - timedelta(days=OBSERVABLE_DAYS)
    has_goal = profile["achieved_goal"].null_count() < profile.height or profile.height == 0
    goal = pl.col("achieved_goal")
    users = profile.group_by("user_id").agg(
        pl.len().cast(pl.Int64).alias("sessions"),
        pl.col("n_hits").sum().cast(pl.Int64).alias("hits"),
        pl.col("session_start").min().alias("first_window_session"),
        pl.col("session_start").max().alias("last_window_session"),
        (goal.sum().cast(pl.Int64) if has_goal else pl.lit(None, dtype=pl.Int64)).alias("sessions_with_goal"),
        ((goal.max() == 1) if has_goal else pl.lit(None, dtype=pl.Boolean)).alias("achieved_goal"),
    )
    return (
        users.join(first_seen, on="user_id", how="left")
        .with_columns(
            pl.lit(journey_id).alias("journey_id"),
            (pl.col("first_seen") <= cutoff).alias("is_observable"),
        )
        .select(USER_PROFILE_COLUMNS)
        .sort("user_id")
    )


def _number(value: object) -> float | None:
    return round(float(value), 4) if isinstance(value, int | float) else None


def _stats(values: pl.Series, name: str, unit: str, section: str, note: str) -> list[CardRow]:
    """Mediana, media y p90 (interpolación lineal); nulos si no hay valores."""
    empty = values.is_empty()
    stats = {
        "median": None if empty else _number(values.median()),
        "mean": None if empty else _number(values.mean()),
        "p90": None if empty else _number(values.quantile(0.9, interpolation="linear")),
    }
    return [CardRow(section, f"{k}_{name}", v, unit, note) for k, v in stats.items()]


def profile_rows(sessions: pl.DataFrame, users: pl.DataFrame, runs: pl.DataFrame, journey: Journey) -> list[CardRow]:
    """Métricas de spec 03 §3 para la data card (todas `info`)."""
    n = sessions.height
    single = int(sessions["is_single_step"].sum())
    deep = int((sessions["n_steps"] >= 3).sum())
    observable = users.filter(pl.col("is_observable"))
    one = int((users["sessions"] == 1).sum())
    rows = [
        CardRow("sessions", "single_step_sessions_pct", pct(single, n), "pct", of(single, n, "window sessions")),
        CardRow("sessions", "sessions_reaching_step_3_pct", pct(deep, n), "pct", of(deep, n, "window sessions")),
        *_stats(sessions["n_hits"], "hits_per_session", "hits", "sessions", "hits from the session start"),
        *_stats(observable["sessions"], "sessions_per_user", "sessions", "users",
                f"{observable.height} observable users (first visit >= {OBSERVABLE_DAYS} days before the end)"),
        CardRow("users", "single_session_users_pct", pct(one, users.height), "pct",
                of(one, users.height, "window users")),
        CardRow("users", "users_observable_pct", pct(observable.height, users.height), "pct",
                of(observable.height, users.height, "window users")),
    ]  # fmt: skip
    return rows + goal_rows(sessions, users, runs, journey)


def goal_rows(sessions: pl.DataFrame, users: pl.DataFrame, runs: pl.DataFrame, journey: Journey) -> list[CardRow]:
    """Tasas de meta y `goal_without_attempt_pct`; nada en journeys sin meta primaria."""
    primary = journey.config.primary_goal()
    if primary is None or primary.type != "reaches_node" or sessions["achieved_goal"].null_count() == sessions.height:
        return []
    achieved = sessions.filter(pl.col("achieved_goal") == 1)
    users_goal = int(users["achieved_goal"].sum())
    rows = [
        CardRow("goal", "session_goal_rate_pct", pct(achieved.height, sessions.height), "pct",
                of(achieved.height, sessions.height, "window sessions")),
        CardRow("goal", "user_goal_rate_pct", pct(users_goal, users.height), "pct",
                of(users_goal, users.height, "window users")),
    ]  # fmt: skip
    if not primary.attempt_nodes:
        return [
            *rows,
            CardRow("goal", "goal_without_attempt_pct", None, "pct", "n/a: the primary goal has no attempt_nodes"),
        ]
    touched = (
        runs.join(achieved.select(SESSION_KEY), on=SESSION_KEY, how="semi")
        .group_by(SESSION_KEY)
        .agg(pl.col("state").is_in(primary.attempt_nodes).any().alias("t"))
    )
    without = int((~touched["t"]).sum())
    note = of(without, achieved.height, "sessions that reach the goal")
    return [*rows, CardRow("goal", "goal_without_attempt_pct", pct(without, achieved.height), "pct", note)]
