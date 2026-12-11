"""Chequeos de la data card sobre los hits limpios (spec 03 §2).

- Integridad de la fuente (`event_id` repetido, sesión con dos usuarios, mismo nodo en el mismo segundo,
  sesiones > 24 h): sobre **todos** los hits limpios (`events`, toda la historia). Describen la fuente, no la ventana.
- Tamaño y tiempo: sobre la ventana (`eda_base`, `eda_daily`).
- Efecto del tope de nodos: sobre la ventana; sin tope, la fila es `n/a`.

"Mismo nodo" se compara con el nodo normalizado **antes del tope**: dos páginas distintas que caen en `other_label`
en el mismo segundo no son un tag disparado dos veces.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from statistics import mean, stdev

import polars as pl

from ja.config import Journey
from ja.explore.card import CardRow, of, pct

SESSION_KEY = ["user_id", "session_id"]
MISSING = "_MISSING"
DAY_SECS = 86_400


def precap_state(other_label: str | None) -> pl.Expr:
    """Nodo antes del tope: `state`, o el crudo normalizado (sin espacios, minúsculas) si cayó en `other_label`."""
    if other_label is None:
        return pl.col("state")
    raw = pl.lit("raw:") + pl.col("state_raw").str.strip_chars().str.to_lowercase()
    return pl.when(pl.col("state") == other_label).then(raw).otherwise(pl.col("state"))


def other_label(journey: Journey) -> str | None:
    nodes = journey.config.nodes
    return nodes.resolved_other_label() if nodes.top_n_by_users is not None else None


def integrity_counts(events: pl.DataFrame, other_label: str | None) -> dict[str, int]:
    key = precap_state(other_label)
    same = events.with_columns(key.alias("_k")).select(
        (pl.col("same_ts_as_prev") & (pl.col("_k") == pl.col("_k").shift(1).over(SESSION_KEY))).sum()
    )
    per_hit = events.group_by("hit_id").agg(pl.struct(SESSION_KEY).n_unique().alias("n"))
    users = events.group_by("session_id").agg(pl.col("user_id").n_unique().alias("n"))
    visits = events.group_by(SESSION_KEY).agg(((pl.col("ts").max() - pl.col("ts").min()).dt.total_seconds()).alias("d"))
    return {
        "rows_kept": events.height,
        "same_second_same_state_rows": int(same.item()),
        "event_id_in_multiple_sessions_rows": int((per_hit["n"] - 1).sum()),
        "sessions_with_multiple_users": int((users["n"] > 1).sum()),
        "session_ids": users.height,
        "sessions_over_24h": int((visits["d"] > DAY_SECS).sum()),
        "visits": visits.height,
    }


def integrity_rows(counts: dict[str, int], placeholders: int, rows_read: int) -> list[CardRow]:
    kept, visits, ids = counts["rows_kept"], counts["visits"], counts["session_ids"]
    same, repeated = counts["same_second_same_state_rows"], counts["event_id_in_multiple_sessions_rows"]
    multi, long = counts["sessions_with_multiple_users"], counts["sessions_over_24h"]
    return [
        CardRow("quality", "same_second_same_state_rows_pct", pct(same, kept), "pct", of(same, kept, "clean rows")),
        CardRow("quality", "event_id_in_multiple_sessions_pct", pct(repeated, kept), "pct",
                of(repeated, kept, "clean rows (repeats beyond the first session)")),
        CardRow("quality", "sessions_with_multiple_users_pct", pct(multi, ids), "pct",
                of(multi, ids, "distinct session ids")),
        CardRow("quality", "sessions_over_24h_pct", pct(long, visits), "pct", of(long, visits, "clean sessions")),
        CardRow("quality", "placeholder_state_hits_pct", pct(placeholders, rows_read), "pct",
                of(placeholders, rows_read, "rows read")),
    ]  # fmt: skip


def complete_weeks(first_day: date, last_day: date) -> int:
    """Semanas lunes–domingo enteras dentro de la ventana."""
    monday = first_day + timedelta(days=(7 - first_day.weekday()) % 7)
    return max(0, ((last_day - monday).days + 1) // 7)


def size_rows(base: pl.DataFrame, window_raw_rows: int) -> list[CardRow]:
    """Tamaño de la ventana: filas, usuarios, sesiones, páginas, concentración, hora pico, filas conservadas."""
    named = base.filter(pl.col("state") != MISSING)
    hits_by_state = named.group_by("state").len().sort(["len", "state"], descending=[True, False])
    top5 = int(hits_by_state.head(5)["len"].sum())
    hours = base.group_by("hour").len().sort(["len", "hour"], descending=[True, False])
    sessions = base.select(pl.struct(SESSION_KEY).n_unique()).item() if base.height else 0
    rows = base.height
    return [
        CardRow("size", "rows", float(rows), "rows", "clean hits of sessions that start in the window"),
        CardRow("size", "users", float(base["user_id"].n_unique()), "users"),
        CardRow("size", "sessions", float(sessions), "sessions", "includes sessions that never reach a start node"),
        CardRow("size", "distinct_states", float(hits_by_state.height), "states", f"without {MISSING}"),
        CardRow("size", "top5_states_hit_share_pct", pct(top5, rows), "pct", of(top5, rows, "window hits")),
        CardRow("time", "peak_hour_of_day", float(hours["hour"][0]) if hours.height else None, "hour",
                "hour of day with most hits, as stored in the source"),
        CardRow("size", "rows_kept_in_base_pct", pct(rows, window_raw_rows), "pct",
                of(rows, window_raw_rows, "rows read with a timestamp in the window")),
    ]  # fmt: skip


def time_rows(daily: pl.DataFrame, first_day: date, last_day: date) -> list[CardRow]:
    present = daily.filter(~pl.col("is_missing"))["sessions"].to_list()
    avg = mean(present) if present else None
    cv = stdev(present) / avg if avg and len(present) > 1 else None
    window = f"{first_day.isoformat()} to {last_day.isoformat()}"
    return [
        CardRow("time", "window_days", float(daily.height), "days", window),
        CardRow("time", "complete_weeks", float(complete_weeks(first_day, last_day)), "weeks", "Monday to Sunday"),
        CardRow("time", "missing_days", float(daily["is_missing"].sum()), "days", "days without hits"),
        CardRow("time", "anomalous_days", float(daily["is_anomalous"].sum()), "days", "|robust z| > 3.5"),
        CardRow("time", "avg_daily_sessions", round(avg, 4) if avg is not None else None, "sessions",
                "days with data"),
        CardRow("time", "daily_sessions_cv", round(cv, 4) if cv is not None else None, "ratio",
                "sample standard deviation / mean, days with data"),
    ]  # fmt: skip


def cap_rows(base: pl.DataFrame, ranking: pl.DataFrame | None, journey: Journey) -> list[CardRow]:
    """Efecto del tope de nodos (`nodes.top_n_by_users`) en la ventana."""
    checks = (
        "nodes_kept_by_cap",
        "other_label_hits_pct",
        "sessions_touching_other_label_pct",
        "steps_merged_by_cap_pct",
    )
    other = other_label(journey)
    if other is None or ranking is None:
        return [CardRow("coverage", c, None, "pct", "n/a: no node cap (nodes.top_n_by_users = null)") for c in checks]
    is_other = pl.col("state") == other
    hits = int(base.select(is_other.sum()).item())
    visits = base.group_by(SESSION_KEY).agg(is_other.any().alias("o"))
    touching = int(visits["o"].sum())
    prev = pl.col("state").shift(1).over(SESSION_KEY)
    prev_key = precap_state(other).shift(1).over(SESSION_KEY)
    flags = base.select(
        (prev.is_null() | (pl.col("state") != prev)).sum().alias("runs"),
        (is_other & (prev == other) & (precap_state(other) != prev_key)).sum().alias("merged"),
    ).row(0, named=True)
    runs, merged = int(flags["runs"]), int(flags["merged"])
    kept = int(ranking["kept"].sum())
    return [
        CardRow("coverage", "nodes_kept_by_cap", float(kept), "states",
                f"of {ranking.height} nodes; rest is '{other}'"),
        CardRow("coverage", "other_label_hits_pct", pct(hits, base.height), "pct",
                of(hits, base.height, "window hits")),
        CardRow("coverage", "sessions_touching_other_label_pct", pct(touching, visits.height), "pct",
                of(touching, visits.height, "window sessions")),
        CardRow("coverage", "steps_merged_by_cap_pct", pct(merged, runs + merged), "pct",
                of(merged, runs + merged, "steps before the cap")),
    ]  # fmt: skip


def window_raw_rows(raw_ts: pl.Series, first_day: date, last_day: date) -> int:
    start = datetime.combine(first_day, datetime.min.time())
    end = datetime.combine(last_day + timedelta(days=1), datetime.min.time())
    return int(((raw_ts >= start) & (raw_ts < end)).sum())
