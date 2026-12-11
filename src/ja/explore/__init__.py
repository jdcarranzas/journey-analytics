"""Explore: volumen diario, chequeos de datos, estabilidad, deriva y hallazgos (spec 03)."""

from __future__ import annotations

from dataclasses import dataclass, field

import polars as pl

from ja.builder import BuildResult
from ja.builder.source import map_columns
from ja.config import Journey
from ja.explore.base import build_eda_base, window_days_range
from ja.explore.card import card_frame
from ja.explore.checks import (
    cap_rows,
    integrity_counts,
    integrity_rows,
    other_label,
    size_rows,
    time_rows,
    window_raw_rows,
)
from ja.explore.daily import build_eda_daily
from ja.explore.drift import build_navigation_drift, drift_rows
from ja.explore.findings import build_findings
from ja.explore.profiles import build_session_profile, build_user_profile, profile_rows
from ja.explore.source_checks import read_source_raw, source_rows
from ja.explore.stability import build_state_stability, stability_rows
from ja.explore.summary import build_facts, build_summary
from ja.explore.weekly import build_state_weekly, complete_week_starts, concentration_rows, segment_rows

__all__ = ["ExploreResult", "run_explore"]


@dataclass
class ExploreResult:
    eda_base: pl.DataFrame
    eda_daily: pl.DataFrame
    eda_data_card: pl.DataFrame
    eda_session_profile: pl.DataFrame
    eda_user_profile: pl.DataFrame
    eda_state_weekly: pl.DataFrame
    eda_state_stability: pl.DataFrame
    eda_navigation_drift: pl.DataFrame
    eda_findings: pl.DataFrame
    eda_summary: pl.DataFrame
    counts: dict[str, int] = field(default_factory=dict[str, int])

    def tables(self) -> dict[str, pl.DataFrame]:
        return {
            "eda_base": self.eda_base,
            "eda_daily": self.eda_daily,
            "eda_data_card": self.eda_data_card,
            "eda_session_profile": self.eda_session_profile,
            "eda_user_profile": self.eda_user_profile,
            "eda_state_weekly": self.eda_state_weekly,
            "eda_state_stability": self.eda_state_stability,
            "eda_navigation_drift": self.eda_navigation_drift,
            "eda_findings": self.eda_findings,
            "eda_summary": self.eda_summary,
        }


def run_explore(result: BuildResult, journey: Journey) -> ExploreResult:
    """Etapa `explore`: corre después del Builder, sobre la ventana de análisis (los chequeos de fuente, sobre todo)."""
    config = journey.config
    context = result.context
    first_day, last_day = window_days_range(context.data_start, context.data_end, config.analysis.window_days)
    base = build_eda_base(result.events, first_day)
    daily = build_eda_daily(base, first_day, last_day, config.journey_id)

    raw = read_source_raw(config)
    rows, counts = source_rows(raw, result.stats, config)
    integrity = integrity_counts(result.events, other_label(journey))
    counts.update(integrity)
    rows += integrity_rows(integrity, counts["placeholder_state_rows"], result.stats.rows_read)
    raw_ts = map_columns(raw, config)["ts"]
    rows += size_rows(base, window_raw_rows(raw_ts, first_day, last_day))
    rows += time_rows(daily, first_day, last_day)
    rows += cap_rows(base, result.node_ranking, journey)
    sessions = build_session_profile(result.window_sessions(config.analysis.window_days), result.runs, journey)
    users = build_user_profile(sessions, result.events, context.data_end, config.journey_id)
    rows += profile_rows(sessions, users, result.runs, journey)
    weekly = build_state_weekly(base, first_day, last_day, config.journey_id)
    stability = build_state_stability(base, weekly, config.journey_id)
    segments = list(config.segments.columns)
    weeks = complete_week_starts(first_day, last_day)
    drift = build_navigation_drift(base, weeks, config.run.seed, config.journey_id)
    rows += concentration_rows(base)
    rows += segment_rows(sessions, segments, weeks)
    rows += stability_rows(stability)
    rows += drift_rows(drift)
    card = card_frame(rows, config.journey_id, tuple(segments))
    facts = build_facts(journey, (first_day, last_day), card, daily, stability, drift)
    findings = build_findings(card, facts, config.journey_id)
    summary = build_summary(config.journey_id, facts, findings)
    tables = (base, daily, card, sessions, users, weekly, stability, drift, findings, summary)
    return ExploreResult(*tables, counts)
