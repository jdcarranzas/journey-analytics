"""Builder: hits → events, runs y sessions (spec 01)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import polars as pl

from ja.builder.checks import BuilderCheckError, run_builder_checks
from ja.builder.events import build_events
from ja.builder.runs import build_runs
from ja.builder.sessions import build_sessions, sessions_in_window
from ja.builder.source import SourceStats, resolve_now
from ja.builder.visits import VisitContext
from ja.config import Journey

__all__ = ["BuildResult", "BuilderCheckError", "build", "resolve_now", "sessions_in_window"]


@dataclass
class BuildResult:
    events: pl.DataFrame
    runs: pl.DataFrame
    sessions: pl.DataFrame
    node_ranking: pl.DataFrame | None
    stats: SourceStats
    context: VisitContext

    def window_sessions(self, window_days: int | None) -> pl.DataFrame:
        """Sesiones de la ventana de análisis (las que usan Explore, Friction y Paths)."""
        return sessions_in_window(self.sessions, window_days, self.context.data_end)


def build(journey: Journey, now: datetime | None) -> BuildResult:
    """Builder sobre toda la historia + chequeos internos (fallan la corrida si no se cumplen)."""
    built = build_events(journey, now)
    if built.events.is_empty():
        raise BuilderCheckError(["la fuente no tiene hits válidos"])
    runs, starts = build_runs(built.events, journey)
    sessions, visits, context = build_sessions(built.events, runs, starts, journey)
    segments = list(journey.config.segments.columns)
    run_builder_checks(built.events, runs, sessions, visits, context, segments)
    return BuildResult(built.events, runs, sessions, built.node_ranking, built.stats, context)
