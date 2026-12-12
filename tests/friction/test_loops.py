"""Fricción por sesión y loops (JA-21)."""

from __future__ import annotations

import polars as pl
import pytest

from ja.friction.groups import ALL
from ja.friction.loops import loops, pingpong_share, session_friction
from tests.friction.conftest import JOURNEYS, Run
from tests.friction.test_friction import runs_from

# s1: X A B A C A B A → loops A·B (pasos 4 y 8) y A·C (paso 6) · s2: X A B A → A·B · s3: X (un paso)
PATHS = {
    "s1": [(p, 10 * i) for i, p in enumerate("XABACABA")],
    "s2": [(p, 10 * i) for i, p in enumerate("XABA")],
    "s3": [("X", 0)],
}


def _sessions(goal_step: dict[str, int]) -> pl.DataFrame:
    return pl.DataFrame(
        {"user_id": ["u"] * 3, "session_id": list(PATHS), "outcome__g__step": [goal_step.get(s) for s in PATHS]},
        schema_overrides={"outcome__g__step": pl.Int64},
    )


def test_loops_by_hand() -> None:
    table = loops(runs_from(PATHS), n_sessions=3, structural=["C"])
    assert table.rows() == [
        ("A", "B", False, 3, 2, pytest.approx(2 / 3)),
        ("A", "C", True, 1, 1, pytest.approx(1 / 3)),
    ]


def test_session_friction_by_hand() -> None:
    out = {r["session_id"]: r for r in session_friction(runs_from(PATHS), _sessions({"s1": 5}), "g").to_dicts()}
    s1 = out["s1"]
    # llegadas: pasos 2–8; vuelven a algo visto tras los pasos 3 (→A), 5 (→A), 6 (→B), 7 (→A)
    assert (s1["arrivals"], s1["backtracks"], s1["session_friction_score"]) == (7, 4, pytest.approx(4 / 7))
    # meta en el paso 5: antes, llegadas 2, 3, 4 y un backtrack (el 3)
    assert (s1["pre_goal_arrivals"], s1["pre_goal_backtracks"]) == (3, 1)
    assert s1["pre_goal_friction_score"] == pytest.approx(1 / 3)
    assert out["s2"]["pre_goal_friction_score"] == out["s2"]["session_friction_score"] == pytest.approx(1 / 3)
    assert out["s3"]["session_friction_score"] is None and not out["s3"]["has_pingpong"]
    multi, share = pingpong_share(session_friction(runs_from(PATHS), _sessions({}), "g"))
    assert (multi, share) == (2, 1.0)  # s3 no es multipágina


def test_without_goal_pre_goal_is_null() -> None:
    out = session_friction(runs_from(PATHS), _sessions({}), None)
    assert out["pre_goal_friction_score"].is_null().all() and out["pre_goal_arrivals"].is_null().all()


@pytest.mark.parametrize("name", JOURNEYS)
def test_journeys_loops_and_sessions(runs: dict[str, Run], name: str) -> None:
    run = runs[name]
    window = run.build.window_sessions(run.journey.config.analysis.window_days)
    by_session = run.friction.session_friction
    assert by_session.height == window.height
    assert by_session.filter(pl.col("arrivals") == 0)["session_friction_score"].is_null().all()
    everyone = run.friction.loops.filter(pl.col("segment") == ALL)
    assert (
        everyone["loops"].sum()
        == run.build.runs.join(window.select("user_id", "session_id"), on=["user_id", "session_id"], how="semi")[
            "is_pingpong"
        ].sum()
    )
    assert everyone.select("returns_to", "via").is_unique().all()
    assert everyone["loops"].to_list() == sorted(everyone["loops"].to_list(), reverse=True)
    depth = run.friction.engagement_depth.filter((pl.col("segment") == ALL) & (pl.col("k") == 1))
    assert depth["multipage_sessions"][0] == int((window["n_steps"] > 1).sum())
