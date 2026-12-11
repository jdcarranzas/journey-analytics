"""Explore: volumen diario, chequeos de datos, estabilidad, deriva y hallazgos (spec 03)."""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from ja.builder import BuildResult
from ja.config import Journey
from ja.explore.base import build_eda_base, window_days_range
from ja.explore.daily import build_eda_daily

__all__ = ["ExploreResult", "run_explore"]


@dataclass
class ExploreResult:
    eda_base: pl.DataFrame
    eda_daily: pl.DataFrame

    def tables(self) -> dict[str, pl.DataFrame]:
        return {"eda_base": self.eda_base, "eda_daily": self.eda_daily}


def run_explore(result: BuildResult, journey: Journey) -> ExploreResult:
    """Etapa `explore`: corre después del Builder, sobre la ventana de análisis."""
    context = result.context
    first_day, last_day = window_days_range(context.data_start, context.data_end, journey.config.analysis.window_days)
    base = build_eda_base(result.events, first_day)
    daily = build_eda_daily(base, first_day, last_day, journey.config.journey_id)
    return ExploreResult(eda_base=base, eda_daily=daily)
