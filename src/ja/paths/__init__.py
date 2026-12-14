"""Paths: ¿qué rutas y qué páginas van de la mano con el éxito? (spec 05).

Corre después de Friction, sobre las mismas sesiones de la ventana. Cada análisis se repite por meta (la primaria y cada
meta `return`) y por grupo de segmento (los de `ja.friction.groups` más los `extra_segments` de la meta).
"""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from ja.builder import BuildResult
from ja.config import Journey
from ja.friction.groups import SESSION_KEY, Coverage
from ja.paths.goals import path_goals

__all__ = ["PathsResult", "run_paths"]


@dataclass
class PathsResult:
    segment_coverage: pl.DataFrame

    def tables(self) -> dict[str, pl.DataFrame | None]:
        return {"segment_coverage": self.segment_coverage}


def run_paths(result: BuildResult, journey: Journey) -> PathsResult:
    config = journey.config
    sessions = result.window_sessions(config.analysis.window_days)
    runs = result.runs.join(sessions.select(SESSION_KEY), on=SESSION_KEY, how="semi")
    coverage = Coverage(config.journey_id, config.thresholds.min_segment_sessions, "paths")
    path_goals(runs, sessions, journey)
    return PathsResult(coverage.frame())
