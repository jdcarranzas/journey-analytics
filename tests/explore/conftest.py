"""Los 4 journeys sintéticos pasados por Builder + Explore una sola vez por sesión de tests."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import pytest

from ja.builder import BuildResult, build, resolve_now
from ja.config import Journey, load_config
from ja.explore import ExploreResult, run_explore

JOURNEYS = ("eventos", "portada", "articulos", "guia")
NOW = datetime(2026, 7, 31).date()


@dataclass
class Explored:
    journey: Journey
    build: BuildResult
    explore: ExploreResult


@pytest.fixture(scope="session")
def explored() -> dict[str, Explored]:
    out: dict[str, Explored] = {}
    for name in JOURNEYS:
        journey = load_config(f"configs/{name}.json", [{"run": {"now": NOW.isoformat()}}])
        result = build(journey, resolve_now(journey.config.run.now))
        out[name] = Explored(journey, result, run_explore(result, journey))
    return out
