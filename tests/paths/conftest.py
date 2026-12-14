"""Los 4 journeys sintéticos pasados por Builder + Paths una sola vez por sesión de tests."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from ja.builder import BuildResult, build, resolve_now
from ja.config import Journey, load_config
from ja.friction.groups import SESSION_KEY
from ja.paths import PathsResult, run_paths
from ja.paths.goals import PathGoal, path_goals

JOURNEYS = ("eventos", "portada", "articulos", "guia")


@dataclass
class Run:
    journey: Journey
    build: BuildResult
    paths: PathsResult
    goals: dict[str, PathGoal]


@pytest.fixture(scope="session")
def runs() -> dict[str, Run]:
    out: dict[str, Run] = {}
    for name in JOURNEYS:
        journey = load_config(f"configs/{name}.json", [{"run": {"now": "2026-07-31"}}])
        result = build(journey, resolve_now(journey.config.run.now))
        sessions = result.window_sessions(journey.config.analysis.window_days)
        steps = result.runs.join(sessions.select(SESSION_KEY), on=SESSION_KEY, how="semi")
        goals = {g.name: g for g in path_goals(steps, sessions, journey)}
        out[name] = Run(journey, result, run_paths(result, journey), goals)
    return out
