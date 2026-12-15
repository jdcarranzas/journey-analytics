"""Paths: ¿qué rutas y qué páginas van de la mano con el éxito? (spec 05).

Corre después de Friction, sobre las mismas sesiones de la ventana. Cada análisis se repite por meta (la primaria y cada
meta `return`) y por grupo de segmento (los de `ja.friction.groups` más los `extra_segments` de la meta).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import polars as pl

from ja.builder import BuildResult
from ja.config import Journey
from ja.friction.groups import SESSION_KEY, Coverage, Group, per_group
from ja.paths.entropy import path_entropy
from ja.paths.goals import PathGoal, path_goals
from ja.paths.summary import path_summary

__all__ = ["PathsResult", "run_paths"]


@dataclass
class PathsResult:
    segment_coverage: pl.DataFrame
    path_summary: pl.DataFrame | None = None  # None sin metas
    path_entropy: pl.DataFrame | None = None

    def tables(self) -> dict[str, pl.DataFrame | None]:
        return {"path_summary": self.path_summary, "path_entropy": self.path_entropy}


def run_paths(result: BuildResult, journey: Journey) -> PathsResult:
    config = journey.config
    sessions = result.window_sessions(config.analysis.window_days)
    runs = result.runs.join(sessions.select(SESSION_KEY), on=SESSION_KEY, how="semi")
    coverage = Coverage(config.journey_id, config.thresholds.min_segment_sessions, "paths")
    goals = path_goals(runs, sessions, journey)

    def by_goal(table: str, compute: Callable[[PathGoal, Group], pl.DataFrame]) -> pl.DataFrame | None:
        """`compute` por meta y grupo, con `goal` después de las columnas de segmento."""
        frames = [
            per_group(f"{table}/{goal.name}", goal.groups, coverage,
                      lambda g, goal=goal: compute(goal, g).select(pl.lit(goal.name).alias("goal"), pl.all()))
            for goal in goals
        ]  # fmt: skip
        return pl.concat(frames, how="vertical") if frames else None

    summary = by_goal("path_summary", lambda _, g: path_summary(g.sessions, config.thresholds))
    entropy = by_goal("path_entropy", lambda _, g: path_entropy(g.sessions))
    return PathsResult(coverage.frame(), summary, entropy)
