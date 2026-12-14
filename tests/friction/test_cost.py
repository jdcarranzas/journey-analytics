"""¿Volver cuesta algo? y `friction_reading` (JA-20), con etiquetas cortas (D1)."""

from __future__ import annotations

import polars as pl
import pytest

from ja.friction.cost import exploring_arrivals, friction_reading, page_cost
from ja.friction.friction import arrivals, page_friction
from ja.friction.groups import ALL
from ja.harness.synthetic.specs import all_specs
from tests.friction.conftest import JOURNEYS, Run
from tests.friction.test_friction import runs_from

ABOVE = {
    "is_structural": False, "friction_tier": "above", "backtracked_sessions": 100, "content_sessions": 100,
    "friction_cost_pts": None, "friction_cost_pts_ci_high": None, "friction_cost_steps": 0.1,
    "friction_cost_steps_ci_high": 0.4,
}  # fmt: skip


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"is_structural": True}, "structural"),
        ({"friction_tier": "below"}, "low"),
        ({"friction_tier": "typical"}, "typical"),
        ({"content_sessions": 49}, "insufficient"),
        ({}, "navigation"),  # vuelve más, sin costo medible
        ({"friction_cost_steps": -0.2, "friction_cost_steps_ci_high": -0.05}, "friction_small"),
        ({"friction_cost_steps": -0.6, "friction_cost_steps_ci_high": -0.1}, "friction"),
        ({"friction_cost_pts": -3.0, "friction_cost_pts_ci_high": -0.5}, "friction"),
        ({"friction_cost_pts": -1.0, "friction_cost_pts_ci_high": -0.5}, "friction_small"),
        ({"friction_cost_pts": 4.0, "friction_cost_pts_ci_high": 6.0}, "navigation"),  # volver va con MÁS meta
    ],
)
def test_reading_by_value(change: dict[str, object], expected: str) -> None:
    assert friction_reading(ABOVE | change, min_sessions=50) == expected


def _sessions(paths: dict[str, list[tuple[str, int]]], goal_step: dict[str, int]) -> pl.DataFrame:
    return pl.DataFrame(
        {"user_id": ["u"] * len(paths), "session_id": list(paths), "n_steps": [len(p) for p in paths.values()],
         "outcome__g__step": [goal_step.get(s) for s in paths]},
        schema_overrides={"outcome__g__step": pl.Int64},
    )  # fmt: skip


# Llegadas a B (desde A). Vuelven a A: b1 (2 pasos más, con meta en G) y b2 (1 paso, sin meta).
# Avanzan a C: c1 (3 pasos, meta) · c2 (2 pasos, meta). Fuera: s (sale), t (va a T, estructural), m (meta antes de B).
PATHS = {
    "b1": [("A", 0), ("B", 10), ("A", 20), ("G", 30)],
    "b2": [("A", 0), ("B", 10), ("A", 20)],
    "c1": [("A", 0), ("B", 10), ("C", 20), ("D", 30), ("G", 40)],
    "c2": [("A", 0), ("B", 10), ("C", 20), ("G", 30)],
    "s": [("A", 0), ("B", 10)],
    "t": [("A", 0), ("B", 10), ("T", 20)],
    "m": [("G", 0), ("B", 10), ("C", 20)],
}
GOAL = {"b1": 4, "c1": 5, "c2": 4, "m": 1}


def test_cost_groups_by_hand() -> None:
    arr = arrivals(runs_from(PATHS))
    explore = exploring_arrivals(arr, _sessions(PATHS, GOAL), structural=["T"], goal="g")
    b = {r["state"]: r for r in page_cost(explore, has_goal=True).to_dicts()}["B"]
    assert (b["backtracked_sessions"], b["content_sessions"]) == (2, 2)  # s, t y m quedan fuera
    assert (b["goal_rate_backtracked"], b["goal_rate_content"]) == (0.5, 1.0)
    assert b["friction_cost_pts"] == pytest.approx(-50.0)
    assert (b["remaining_steps_backtracked"], b["remaining_steps_content"]) == (1.5, 2.5)
    assert b["friction_cost_steps"] == pytest.approx(-1.0)


def test_without_goal_only_steps() -> None:
    arr = arrivals(runs_from(PATHS))
    explore = exploring_arrivals(arr, _sessions(PATHS, GOAL), structural=["T"], goal=None)
    b = page_cost(explore, has_goal=False).filter(pl.col("state") == "B").to_dicts()[0]
    assert b["goal_rate_backtracked"] is None and b["friction_cost_pts"] is None
    assert b["content_sessions"] == 3  # sin meta, m también entra
    assert b["friction_cost_steps"] is not None


def test_short_labels() -> None:
    # L: 30 de 40 llegadas salen; Q: 30 de 40 vuelven al origen en 2 s; el resto del contenido avanza despacio
    paths = {f"l{i}": [("A", 0), ("L", 10)] + ([] if i < 30 else [("N", 20)]) for i in range(40)}
    paths |= {f"q{i}": [("A", 0), ("Q", 10), ("A" if i < 30 else "N", 12)] for i in range(40)}
    paths |= {f"n{i}": [("A", 0), ("N", 10), ("M", 60), ("O", 120)] for i in range(300)}
    pages = {r["state"]: r for r in page_friction(arrivals(runs_from(paths)), structural=["O"]).to_dicts()}
    assert (pages["L"]["leave_on_arrival"], pages["L"]["quick_bounce_back"]) == (True, False)
    assert (pages["Q"]["leave_on_arrival"], pages["Q"]["quick_bounce_back"]) == (False, True)
    assert not pages["O"]["leave_on_arrival"]  # estructural: siempre sale, pero no se etiqueta


@pytest.mark.parametrize("name", JOURNEYS)
def test_planted_friction_reading(runs: dict[str, Run], name: str) -> None:
    spec = next(s for s in all_specs() if s.name == name)
    assert spec.friction is not None and spec.explore is not None
    steps = runs[name].friction.step_metrics.filter(pl.col("segment") == ALL)
    reading = dict(steps.select("state", "friction_reading").rows())
    assert reading[spec.explore.page] == "navigation"
    assert reading[spec.friction.page] == "friction"
    if name == "portada":  # JA-24a: el costo supera con margen el mínimo de 0.5 pasos
        cost = steps.filter(pl.col("state") == spec.friction.page)["friction_cost_steps_ci_high"].item()
        assert cost < -0.5
    if runs[name].journey.config.primary_goal() is None:
        assert steps["friction_cost_pts"].is_null().all() and steps["goal_rate_content"].is_null().all()
