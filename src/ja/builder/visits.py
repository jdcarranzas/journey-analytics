"""Visita completa: retornos con censura, tipo de visita y segmentos (spec 01 §5.3, §5.4, §5.6).

Usa toda la historia de cada usuario, también las visitas que no tocan un nodo de inicio.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import polars as pl

from ja.config import Journey
from ja.config.models import GoalConfig

SESSION_KEY = ["user_id", "session_id"]
RETURN_DAYS = (7, 14, 30)
UNKNOWN_DAYS = 30
SECONDS_PER_DAY = 86_400.0
UNKNOWN = "unknown"
OTHER = "Other"


@dataclass(frozen=True)
class VisitContext:
    data_start: datetime
    data_end: datetime


def _first_values(events: pl.DataFrame, journey: Journey) -> pl.DataFrame:
    """Inicio, fin, nodos tocados para retornos dirigidos y primer valor no nulo de cada segmento."""
    to_nodes = sorted({n for g in journey.config.goals_of("return") for n in g.to or []})
    return events.group_by(SESSION_KEY, maintain_order=True).agg(
        pl.col("ts").min().alias("session_start"),
        pl.col("ts").max().alias("session_end"),
        *[pl.col("state").is_in([n]).any().alias(f"_touch:{n}") for n in to_nodes],
        *[pl.col(s).drop_nulls().first().alias(f"_raw:{s}") for s in journey.config.segments.columns],
    )


def _returned(days: int, data_end: datetime, extra: pl.Expr | None = None) -> pl.Expr:
    """1 si la siguiente sesión empieza dentro de `days` días desde el fin de ésta; nulo si está censurada."""
    gap = (pl.col("next_session_start") - pl.col("session_end")).dt.total_seconds()
    came_back = pl.col("next_session_start").is_not_null() & (gap <= days * SECONDS_PER_DAY)
    if extra is not None:
        came_back &= extra
    censored = pl.col("session_end") > data_end - timedelta(days=days)
    return pl.when(censored).then(None).otherwise(came_back.cast(pl.Int8))


def _directed_condition(goal: GoalConfig) -> pl.Expr | None:
    condition: pl.Expr | None = None
    if goal.to:
        touches = [pl.col(f"_touch:{n}").shift(-1).over("user_id") for n in goal.to]
        condition = pl.any_horizontal(touches).fill_null(False)
    if goal.via is not None:
        via = (pl.col(f"_raw:{goal.via.segment}").shift(-1).over("user_id") == goal.via.value).fill_null(False)
        condition = via if condition is None else condition & via
    return condition


def _bucket_segments(visits: pl.DataFrame, journey: Journey, keys: pl.DataFrame) -> pl.DataFrame:
    """Top `max_values` valores por sesiones del journey (desempate alfabético); resto `Other`; nulo `unknown`."""
    in_journey = visits.join(keys, on=SESSION_KEY, how="semi")
    exprs: list[pl.Expr] = []
    for segment in journey.config.segments.columns:
        raw = f"_raw:{segment}"
        top = (
            in_journey.filter(pl.col(raw).is_not_null())
            .group_by(raw)
            .agg(pl.len().alias("n"))
            .sort(["n", raw], descending=[True, False])
            .head(journey.config.segments.max_values)
            .get_column(raw)
            .to_list()
        )
        exprs.append(
            pl.when(pl.col(raw).is_null())
            .then(pl.lit(UNKNOWN))
            .when(pl.col(raw).is_in(top))
            .then(pl.col(raw))
            .otherwise(pl.lit(OTHER))
            .alias(segment)
        )
    return visits.with_columns(exprs)


def build_visits(events: pl.DataFrame, journey: Journey, keys: pl.DataFrame) -> tuple[pl.DataFrame, VisitContext]:
    context = VisitContext(data_start=events["ts"].min(), data_end=events["ts"].max())  # type: ignore[arg-type]
    unknown_until = context.data_start + timedelta(days=UNKNOWN_DAYS)
    visits = _first_values(events, journey).sort(["user_id", "session_start", "session_id"])
    rank = pl.int_range(1, pl.len() + 1, dtype=pl.Int64).over("user_id")
    visits = visits.with_columns(
        rank.alias("session_rank"),
        pl.col("session_end").shift(1).over("user_id").alias("_prev_end"),
        pl.col("session_start").shift(-1).over("user_id").alias("next_session_start"),
    ).with_columns(
        pl.when(pl.col("session_rank") > 1)
        .then(pl.lit("returning"))
        .when(pl.col("session_start") < unknown_until)
        .then(pl.lit(UNKNOWN))
        .otherwise(pl.lit("new"))
        .alias("visit_type"),
        ((pl.col("session_end") - pl.col("session_start")).dt.total_seconds()).cast(pl.Float64).alias("duration_secs"),
        ((pl.col("session_start") - pl.col("_prev_end")).dt.total_seconds() / SECONDS_PER_DAY).alias(
            "days_since_prev_session"
        ),
        ((pl.col("next_session_start") - pl.col("session_end")).dt.total_seconds() / SECONDS_PER_DAY).alias(
            "days_to_next_session"
        ),
        *[_returned(n, context.data_end).alias(f"returned_{n}d") for n in RETURN_DAYS],
        *[
            _returned(g.days, context.data_end, _directed_condition(g)).alias(f"returned__{g.name}")
            for g in journey.config.goals_of("return")
        ],
    )
    visits = _bucket_segments(visits, journey, keys)
    helper = [c for c in visits.columns if c.startswith(("_touch:", "_raw:", "_prev_end"))]
    return visits.drop(helper), context
