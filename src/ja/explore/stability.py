"""Estabilidad de páginas (`eda_state_stability`, spec 03 §5), sobre las semanas completas de `eda_state_weekly`.

Por página, con su serie de visitas por semana completa (0 en las semanas sin visitas):

- `first_seen` / `last_seen`: lunes de la primera / última semana completa con visitas.
- `late_start`: `first_seen` después de la primera semana completa; `early_end`: `last_seen` antes de la última.
- `zero_weeks`: semanas en 0 entre `first_seen` y `last_seen`; `gaps` si hay alguna.
- `weekly_cv`: desvío estándar muestral / media de la serie entre `first_seen` y `last_seen` (nulo con < 2 semanas);
  `volatile` si > 0.40.
- `second_vs_first_half`: media de la segunda mitad de las semanas completas / media de la primera (con un número impar
  de semanas, la del medio no cuenta; nulo si la primera mitad es 0); `level_shift` si > 2 o < 0.5.
- `overall_session_share`: visitas de la ventana que tocan la página / visitas de la ventana; `low_volume` si < 0.1 %.
  `overall_hit_share`: hits de la página / hits de la ventana (participación en vistas).

Los conteos de la data card no cuentan las páginas `low_volume`: con pocas visitas, huecos y volatilidad son ruido.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from statistics import mean, stdev

import polars as pl

from ja.explore.card import CardRow

SESSION_KEY = ["user_id", "session_id"]
MISSING = "_MISSING"
VOLATILE_CV = 0.40
SHIFT_UP, SHIFT_DOWN = 2.0, 0.5
LOW_VOLUME_SHARE = 0.001
STABILITY_COLUMNS = [
    "journey_id", "state", "overall_session_share", "overall_hit_share", "first_seen", "last_seen",
    "complete_weeks_active", "zero_weeks", "weekly_cv", "second_vs_first_half", "flags",
]  # fmt: skip
LATE_OR_EARLY = ("late_start", "early_end")
UNSTABLE = ("gaps", "volatile", "level_shift")


@dataclass(frozen=True)
class SeriesStats:
    first: int | None
    last: int | None
    active: int
    zero_weeks: int
    cv: float | None
    ratio: float | None
    flags: tuple[str, ...]


def series_stats(series: list[int]) -> SeriesStats:
    """Columnas y flags de una página a partir de su serie por semana completa (excepto `low_volume`)."""
    active = [i for i, v in enumerate(series) if v > 0]
    half = len(series) // 2
    first_half = mean(series[:half]) if half else 0
    ratio = mean(series[len(series) - half :]) / first_half if first_half > 0 else None
    first = last = cv = None
    zero_weeks = 0
    flags: list[str] = []
    if active:
        first, last = active[0], active[-1]
        span = series[first : last + 1]
        zero_weeks = span.count(0)
        cv = stdev(span) / mean(span) if len(span) > 1 else None
        flags += ["late_start"] if first > 0 else []
        flags += ["early_end"] if last < len(series) - 1 else []
        flags += ["gaps"] if zero_weeks else []
    flags += ["volatile"] if cv is not None and cv > VOLATILE_CV else []
    flags += ["level_shift"] if ratio is not None and (ratio > SHIFT_UP or ratio < SHIFT_DOWN) else []
    return SeriesStats(first, last, len(active), zero_weeks, cv, ratio, tuple(flags))


def build_state_stability(base: pl.DataFrame, weekly: pl.DataFrame, journey_id: str) -> pl.DataFrame:
    weeks: list[date] = sorted(weekly.filter(pl.col("complete_week"))["week"].unique().to_list())
    named = base.filter(pl.col("state") != MISSING)
    visits = base.select(pl.struct(SESSION_KEY).n_unique()).item() if base.height else 0
    overall = named.group_by("state").agg(
        (pl.struct(SESSION_KEY).n_unique() / max(visits, 1)).alias("overall_session_share"),
        (pl.len() / max(base.height, 1)).alias("overall_hit_share"),
    )
    by_state: dict[str, dict[date, int]] = {}
    for row in weekly.filter(pl.col("complete_week")).iter_rows(named=True):
        by_state.setdefault(row["state"], {})[row["week"]] = row["sessions"]
    rows: list[dict[str, object]] = []
    for item in overall.sort("state").iter_rows(named=True):
        s = series_stats([by_state.get(item["state"], {}).get(w, 0) for w in weeks])
        low = ("low_volume",) if item["overall_session_share"] < LOW_VOLUME_SHARE else ()
        rows.append(
            {
                **item, "journey_id": journey_id,
                "first_seen": weeks[s.first] if s.first is not None else None,
                "last_seen": weeks[s.last] if s.last is not None else None,
                "complete_weeks_active": s.active, "zero_weeks": s.zero_weeks, "weekly_cv": s.cv,
                "second_vs_first_half": s.ratio, "flags": ",".join(s.flags + low),
            }
        )  # fmt: skip
    schema = {
        "journey_id": pl.String, "state": pl.String, "overall_session_share": pl.Float64,
        "overall_hit_share": pl.Float64, "first_seen": pl.Date, "last_seen": pl.Date,
        "complete_weeks_active": pl.Int64, "zero_weeks": pl.Int64, "weekly_cv": pl.Float64,
        "second_vs_first_half": pl.Float64, "flags": pl.String,
    }  # fmt: skip
    return pl.DataFrame(rows, schema=schema, orient="row").select(STABILITY_COLUMNS)


def flagged_states(stability: pl.DataFrame, flags: tuple[str, ...]) -> list[str]:
    """Páginas con alguno de `flags`, sin las `low_volume`."""
    return [
        state
        for state, text in stability.select("state", "flags").iter_rows()
        if "low_volume" not in (found := text.split(",")) and any(f in found for f in flags)
    ]


def stability_rows(stability: pl.DataFrame) -> list[CardRow]:
    late_names, unstable_names = flagged_states(stability, LATE_OR_EARLY), flagged_states(stability, UNSTABLE)
    late, unstable = len(late_names), len(unstable_names)
    return [
        CardRow("stability", "states_appearing_late_or_ending_early", float(late), "states",
                "; ".join(late_names[:5]) or "none (low_volume states not counted)"),
        CardRow("stability", "unstable_states", float(unstable), "states",
                "; ".join(unstable_names[:5]) or "none (low_volume states not counted)"),
    ]  # fmt: skip
