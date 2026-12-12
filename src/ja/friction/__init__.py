"""Friction: ¿hasta dónde llega la gente y dónde se atasca? (spec 04).

Corre después de Explore sobre las sesiones **del journey** en la ventana (`sessions`) y sus pasos (`runs`), para `ALL`
y para cada grupo de segmento (`ja.friction.groups`). `step_metrics` (core) junta, por página × grupo, las columnas que
agrega cada análisis.
"""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from ja.builder import BuildResult
from ja.config import Journey
from ja.friction.activity import step_activity
from ja.friction.depth import engagement_depth
from ja.friction.friction import arrivals, friction_pairs, page_friction
from ja.friction.groups import SESSION_KEY, Group, journey_groups, per_group

__all__ = ["FrictionResult", "run_friction"]


@dataclass
class FrictionResult:
    step_metrics: pl.DataFrame
    friction_pairs: pl.DataFrame
    engagement_depth: pl.DataFrame
    segment_coverage: pl.DataFrame

    def tables(self) -> dict[str, pl.DataFrame]:
        return {
            "step_metrics": self.step_metrics,
            "friction_pairs": self.friction_pairs,
            "engagement_depth": self.engagement_depth,
            "segment_coverage": self.segment_coverage,
        }


@dataclass(frozen=True)
class Context:
    """Lo que necesitan los análisis de un grupo, además de sus sesiones."""

    runs: pl.DataFrame  # pasos de las sesiones de la ventana
    journey: Journey

    def group_runs(self, group: Group) -> pl.DataFrame:
        return self.runs.join(group.keys, on=SESSION_KEY, how="semi")

    def page_steps(self, group: Group) -> pl.DataFrame:
        """`step_metrics` de un grupo: actividad (JA-18) + fricción (JA-19), una fila por página."""
        runs = self.group_runs(group)
        activity = step_activity(runs, group.sessions.height, self.structural, self.other_terminals)
        friction = page_friction(arrivals(runs), self.structural)
        return activity.join(friction, on="state", how="left").sort("state")

    @property
    def structural(self) -> list[str]:
        return list(self.journey.derived.structural_nodes)

    @property
    def other_terminals(self) -> list[str]:
        return sorted({n for nodes in self.journey.config.other_terminals.values() for n in nodes})


def run_friction(result: BuildResult, journey: Journey) -> FrictionResult:
    config = journey.config
    sessions = result.window_sessions(config.analysis.window_days)
    ctx = Context(result.runs.join(sessions.select(SESSION_KEY), on=SESSION_KEY, how="semi"), journey)
    groups, coverage = journey_groups(sessions, journey)
    max_position = config.engagement.max_position
    depth = per_group("engagement_depth", groups, coverage, lambda g: engagement_depth(g.sessions, max_position))
    steps = per_group("step_metrics", groups, coverage, ctx.page_steps)
    pairs = per_group("friction_pairs", groups, coverage, lambda g: friction_pairs(arrivals(ctx.group_runs(g))))
    return FrictionResult(steps, pairs, depth, coverage.frame())
