"""Qué miran y quién visita (spec 03 §4): participación semanal por página, concentración y mix de segmentos.

- `eda_state_weekly`: por semana (lunes, fecha del hit) y página, las visitas de `eda_base` con algún hit en la página
  (`sessions`) sobre las visitas con algún hit esa semana (`week_sessions`). Sin `_MISSING`. `complete_week` = la
  semana lunes–domingo cae entera en la ventana.
- Concentración: `states_for_80pct_sessions` = páginas (de mayor a menor) que acumulan el 80 % de los pares
  visita × página de la ventana (`ja.stats.paths_for_share` sobre las visitas por página). Una visita que toca tres
  páginas cuenta en las tres.
- Mix de segmentos: sobre las sesiones **del journey** de la ventana (`sessions`, con el valor de segmento de la
  sesión), por semana de `session_start` y solo semanas completas. `max_weekly_<segmento>_share_swing_pts` = mayor
  cambio, en puntos, de la participación de un valor entre dos semanas completas seguidas.
"""

from __future__ import annotations

from datetime import date, timedelta

import polars as pl

from ja.builder.visits import UNKNOWN
from ja.explore.card import CardRow, of, pct
from ja.stats import paths_for_share

SESSION_KEY = ["user_id", "session_id"]
MISSING = "_MISSING"
STATE_WEEKLY_COLUMNS = ["journey_id", "week", "state", "sessions", "week_sessions", "share", "complete_week"]


def complete_week_starts(first_day: date, last_day: date) -> list[date]:
    """Lunes de las semanas lunes–domingo enteras dentro de la ventana."""
    monday = first_day + timedelta(days=(7 - first_day.weekday()) % 7)
    out: list[date] = []
    while monday + timedelta(days=6) <= last_day:
        out.append(monday)
        monday += timedelta(days=7)
    return out


def build_state_weekly(base: pl.DataFrame, first_day: date, last_day: date, journey_id: str) -> pl.DataFrame:
    weeks = base.group_by("week").agg(pl.struct(SESSION_KEY).n_unique().cast(pl.Int64).alias("week_sessions"))
    per_state = (
        base.filter(pl.col("state") != MISSING)
        .group_by("week", "state")
        .agg(pl.struct(SESSION_KEY).n_unique().cast(pl.Int64).alias("sessions"))
    )
    complete = complete_week_starts(first_day, last_day)
    return (
        per_state.join(weeks, on="week")
        .with_columns(
            pl.lit(journey_id).alias("journey_id"),
            (pl.col("sessions") / pl.col("week_sessions")).alias("share"),
            pl.col("week").is_in(complete).alias("complete_week"),
        )
        .select(STATE_WEEKLY_COLUMNS)
        .sort("week", "state")
    )


def concentration_rows(base: pl.DataFrame) -> list[CardRow]:
    per_state = base.filter(pl.col("state") != MISSING).group_by("state").agg(pl.struct(SESSION_KEY).n_unique())
    counts = [float(c) for c in per_state.to_series(1).to_list()]
    n = paths_for_share(counts, 0.8) if counts else 0
    return [
        CardRow("content", "states_for_80pct_sessions", float(n), "states",
                f"of {len(counts)} states; share of session x state pairs in the window"),
    ]  # fmt: skip


def _max_swing(weekly: pl.DataFrame, segment: str, weeks: list[date]) -> float | None:
    """Mayor |Δ participación| (puntos) de un valor del segmento entre dos semanas completas seguidas."""
    if len(weeks) < 2:
        return None
    shares = (
        weekly.group_by("week", segment)
        .len()
        .with_columns((100.0 * pl.col("len") / pl.col("len").sum().over("week")).alias("p"))
    )
    values = shares[segment].unique().to_list()
    grid = pl.DataFrame({"week": weeks}).join(pl.DataFrame({segment: values}), how="cross")
    full = grid.join(shares, on=["week", segment], how="left", nulls_equal=True).with_columns(pl.col("p").fill_null(0))
    swings = full.sort(segment, "week", nulls_last=True).with_columns(
        (pl.col("p") - pl.col("p").shift(1).over(segment)).abs().alias("d")
    )
    return round(float(swings["d"].max() or 0.0), 4)  # pyright: ignore[reportArgumentType]


def segment_rows(sessions: pl.DataFrame, segments: list[str], weeks: list[date]) -> list[CardRow]:
    """Mix semanal de cada segmento y usuarios vistos con más de un valor (spec 03 §2, §4)."""
    weekly = sessions.with_columns(pl.col("session_start").dt.truncate("1w").dt.date().alias("week")).filter(
        pl.col("week").is_in(weeks)
    )
    rows: list[CardRow] = []
    for segment in segments:
        rows.append(
            CardRow("segments", f"max_weekly_{segment}_share_swing_pts", _max_swing(weekly, segment, weeks), "pts",
                    f"{len(weeks)} complete weeks of journey sessions; finding if > 10 pts")
        )  # fmt: skip
        unknown = int((sessions[segment] == UNKNOWN).sum())
        rows.append(
            CardRow("quality", f"sessions_without_{segment}_pct", pct(unknown, sessions.height), "pct",
                    of(unknown, sessions.height, f"window sessions with no {segment} on any hit ('{UNKNOWN}')"))
        )  # fmt: skip
        per_user = sessions.group_by("user_id").agg(pl.col(segment).drop_nulls().n_unique().alias("n"))
        multi, users = int((per_user["n"] > 1).sum()), per_user.height
        rows.append(
            CardRow("segments", f"users_with_multiple_{segment}_values_pct", pct(multi, users), "pct",
                    of(multi, users, "window users"))
        )  # fmt: skip
    return rows
