"""Friction: ¿hasta dónde llega la gente y dónde se atasca? (spec 04).

Corre después de Explore sobre las sesiones **del journey** en la ventana (`sessions`) y sus pasos (`runs`), para `ALL`
y para cada grupo de segmento (`ja.friction.groups`).
"""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from ja.builder import BuildResult
from ja.config import Journey
from ja.friction.depth import engagement_depth
from ja.friction.groups import journey_groups, per_group

__all__ = ["FrictionResult", "run_friction"]


@dataclass
class FrictionResult:
    engagement_depth: pl.DataFrame
    segment_coverage: pl.DataFrame

    def tables(self) -> dict[str, pl.DataFrame]:
        return {"engagement_depth": self.engagement_depth, "segment_coverage": self.segment_coverage}


def run_friction(result: BuildResult, journey: Journey) -> FrictionResult:
    config = journey.config
    sessions = result.window_sessions(config.analysis.window_days)
    groups, coverage = journey_groups(sessions, journey)
    max_position = config.engagement.max_position
    depth = per_group("engagement_depth", groups, coverage, lambda g: engagement_depth(g.sessions, max_position))
    return FrictionResult(depth, coverage.frame())
