"""Paths: ¿qué rutas y qué páginas van de la mano con el éxito? (spec 05).

Corre después de Friction, sobre las mismas sesiones de la ventana. Cada análisis se repite por meta (la primaria y cada
meta `return`) y por grupo de segmento (los de `ja.friction.groups` más los `extra_segments` de la meta).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import polars as pl

from ja.builder import BuildResult
from ja.config import MISSING, Journey
from ja.friction.groups import SESSION_KEY, Coverage, Group, journey_groups, per_group
from ja.friction.markov import chain_steps, journey_terminals
from ja.paths.attribution import Pages, attribution
from ja.paths.bootstrap import Bootstrap
from ja.paths.chain import RETURN_TERMINALS, Flows, return_steps
from ja.paths.entropy import path_entropy
from ja.paths.goals import PathGoal, path_goals
from ja.paths.page_value import page_value
from ja.paths.summary import path_summary

__all__ = ["PathsResult", "run_paths"]


@dataclass
class PathsResult:
    segment_coverage: pl.DataFrame
    path_summary: pl.DataFrame | None = None  # None sin metas
    path_entropy: pl.DataFrame | None = None
    attribution: pl.DataFrame | None = None
    page_value: pl.DataFrame | None = None

    def tables(self) -> dict[str, pl.DataFrame | None]:
        return {
            "path_summary": self.path_summary,
            "path_entropy": self.path_entropy,
            "attribution": self.attribution,
            "page_value": self.page_value,
        }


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
    minimum = ("min_bootstrap_sessions", config.thresholds.min_bootstrap_sessions)

    def booted(analysis: str, prefix: str, groups: list[Group]) -> Callable[[Group], Bootstrap | None]:
        """El bootstrap de cada grupo, o None si es chico; registra `analysis` en `segment_coverage`."""
        big = {(g.segment, g.value) for g in coverage.included(analysis, groups, minimum)}
        reps = config.thresholds.bootstrap_reps

        def of(g: Group) -> Bootstrap | None:
            key = (g.segment, g.value)
            return Bootstrap(config.run.seed, f"{prefix}/{g.segment}={g.value}", reps) if key in big else None

        return of

    boots = {goal.name: booted(f"attribution_bootstrap/{goal.name}", goal.name, goal.groups) for goal in goals}
    credit = by_goal("attribution", lambda goal, g: _attribution(goal, g, runs, journey, boots[goal.name](g)))
    groups, _ = journey_groups(sessions, journey)
    boot_value = booted("page_value_bootstrap", "page_value", groups)
    value = per_group("page_value", groups, coverage, lambda g: _page_value(g, runs, journey, boot_value(g)))
    return PathsResult(coverage.frame(), summary, entropy, credit, value)


def goal_chain(goal: PathGoal, group_runs: pl.DataFrame, group: Group, journey: Journey) -> tuple[Flows, pl.DataFrame]:
    """La cadena de la meta en el grupo (D2 para `return`) y sus pasos."""
    if goal.config.type == "return":
        reached = group.sessions.filter("reached").select(SESSION_KEY)
        steps = return_steps(group_runs, reached)
        return Flows.from_steps(steps, RETURN_TERMINALS), steps
    steps = chain_steps(group_runs, journey_terminals(journey))
    return Flows.from_steps(steps, journey_terminals(journey)), steps


def not_content(journey: Journey) -> set[str]:
    """Estructurales, nodos de inicio, terminales y las cubetas "Other" y `_MISSING` (spec 05 §2)."""
    terminals = {n for nodes in journey.derived.terminals.values() for n in nodes}
    buckets = {journey.config.nodes.resolved_other_label(), MISSING}
    return {*journey.derived.structural_nodes, *journey.config.sessions.start_at, *terminals, *buckets}


def _page_value(group: Group, runs: pl.DataFrame, journey: Journey, boot: Bootstrap | None) -> pl.DataFrame:
    group_runs = runs.join(group.keys, on=SESSION_KEY, how="semi")
    steps = chain_steps(group_runs, journey_terminals(journey))
    flows = Flows.from_steps(steps, journey_terminals(journey))
    solution = flows.checked(steps, f"{journey.config.journey_id}, page_value, {group.segment} = {group.value}")
    pages = Pages.of(flows, group_runs, not_content(journey), journey.config.thresholds.min_page_sessions)
    return page_value(flows, solution, pages, boot)


def _attribution(
    goal: PathGoal, group: Group, runs: pl.DataFrame, journey: Journey, boot: Bootstrap | None
) -> pl.DataFrame:
    group_runs = runs.join(group.keys, on=SESSION_KEY, how="semi")
    flows, steps = goal_chain(goal, group_runs, group, journey)
    where = f"{journey.config.journey_id}, {goal.name}, {group.segment} = {group.value}"
    solution = flows.checked(steps, where)
    pages = Pages.of(flows, group_runs, not_content(journey), journey.config.thresholds.min_page_sessions)
    return attribution(flows, solution, pages, group.sessions.height, steps, boot)
