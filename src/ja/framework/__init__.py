"""Marco de etapas para journeys educativos (spec 06).

Corre después de Paths y antes de los reportes, solo en journeys con bloque `framework`:

- agrega a `sessions` las columnas de etapa y el tipo de journey de cada visita (`ja.framework.stages`, toda la
  historia, como el Builder);
- calcula las vistas por grupo sobre las sesiones de la ventana (`ja.framework.views`), registradas en
  `segment_coverage` con `stage = framework`.
"""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from ja.builder import BuildResult
from ja.builder.sessions import sessions_in_window
from ja.config import Journey
from ja.framework.stages import add_stage_columns
from ja.framework.views import framework_returns, framework_summary
from ja.friction.groups import journey_groups, per_group

__all__ = ["FrameworkResult", "run_framework"]


@dataclass
class FrameworkResult:
    sessions: pl.DataFrame  # `sessions` con las columnas del marco
    framework_summary: pl.DataFrame
    framework_returns: pl.DataFrame
    segment_coverage: pl.DataFrame

    def tables(self) -> dict[str, pl.DataFrame | None]:
        return {"framework_summary": self.framework_summary, "framework_returns": self.framework_returns}


def run_framework(result: BuildResult, journey: Journey) -> FrameworkResult | None:
    """None si el journey no tiene marco: no escribe nada y sus tablas no cambian."""
    config = journey.config
    fw = config.framework
    if fw is None:
        return None
    sessions = add_stage_columns(result.sessions, result.runs, fw)
    window = sessions_in_window(sessions, config.analysis.window_days, result.context.data_end)
    groups, coverage = journey_groups(window, journey)
    coverage.stage = "framework"
    summary = per_group("framework_summary", groups, coverage, lambda g: framework_summary(g.sessions, config))
    returns = per_group("framework_returns", groups, coverage, lambda g: framework_returns(g.sessions, config))
    return FrameworkResult(sessions, summary, returns, coverage.frame())
