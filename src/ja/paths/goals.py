"""Las metas de Paths: qué sesiones cuentan para cada una, cuáles la logran, su ruta y sus grupos."""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from ja.config import Journey
from ja.config.models import GoalConfig
from ja.friction.groups import SESSION_KEY, Group, session_groups
from ja.paths.routes import session_routes


@dataclass(frozen=True)
class PathGoal:
    config: GoalConfig
    groups: list[Group]  # sus `sessions` llevan además `reached` y las columnas de `session_routes`

    @property
    def name(self) -> str:
        return self.config.name


def path_goals(runs: pl.DataFrame, sessions: pl.DataFrame, journey: Journey) -> list[PathGoal]:
    """La meta primaria (si hay) y cada `return`, en el orden de la config."""
    primary = journey.config.primary_goal()
    goals = [g for g in journey.config.goals if g is primary or g.type == "return"]
    return [_path_goal(goal, runs, sessions, journey) for goal in goals]


def _path_goal(goal: GoalConfig, runs: pl.DataFrame, sessions: pl.DataFrame, journey: Journey) -> PathGoal:
    column = f"returned__{goal.name}" if goal.type == "return" else f"outcome__{goal.name}"
    counted = sessions.filter(pl.col(column).is_not_null()).with_columns((pl.col(column) == 1).alias("reached"))
    routes = session_routes(
        runs.join(counted.select(SESSION_KEY), on=SESSION_KEY, how="semi"),
        goal.nodes,
        journey.derived.key_exclude[goal.name],
        journey.config.path_grouping,
    )
    segments = dict.fromkeys([*journey.derived.segments_all, *goal.extra_segments])
    with_routes = counted.join(routes, on=SESSION_KEY, how="left", maintain_order="left")
    return PathGoal(goal, session_groups(with_routes, tuple(segments)))
