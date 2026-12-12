"""Los 4 journeys sintéticos pasados por Builder + Friction una sola vez por sesión de tests."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from ja.builder import BuildResult, build, resolve_now
from ja.config import Journey, load_config
from ja.friction import FrictionResult, run_friction

JOURNEYS = ("eventos", "portada", "articulos", "guia")


@dataclass
class Run:
    journey: Journey
    build: BuildResult
    friction: FrictionResult


@pytest.fixture(scope="session")
def runs() -> dict[str, Run]:
    out: dict[str, Run] = {}
    for name in JOURNEYS:
        journey = load_config(f"configs/{name}.json", [{"run": {"now": "2026-07-31"}}])
        result = build(journey, resolve_now(journey.config.run.now))
        out[name] = Run(journey, result, run_friction(result, journey))
    return out
