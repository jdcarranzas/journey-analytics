"""Base de Friction (JA-17): grupos, `segment_coverage` y profundidad."""

from __future__ import annotations

import itertools

import polars as pl
import pytest
from hypothesis import given
from hypothesis import strategies as st

from ja.config.models import ThresholdsConfig
from ja.friction.depth import engagement_depth
from ja.friction.groups import ALL, Coverage, per_group, session_groups
from ja.friction.outcome import outcome_summary
from ja.stats import wilson
from tests.friction.conftest import JOURNEYS, Run


def _sessions(steps: list[int], distinct: list[int], channel: list[str]) -> pl.DataFrame:
    n = len(steps)
    return pl.DataFrame(
        {"user_id": [f"u{i}" for i in range(n)], "session_id": ["1"] * n, "n_steps": steps,
         "n_distinct_states": distinct, "channel": channel, "visit_type": ["new"] * n}
    )  # fmt: skip


def test_depth_by_hand() -> None:
    depth = engagement_depth(_sessions([1, 2, 3, 3], [1, 2, 2, 3], ["a"] * 4), max_position=4)
    assert depth["reach_steps"].to_list() == [1.0, 0.75, 0.5, 0.0]
    assert depth["reach_distinct_pages"].to_list() == [1.0, 0.75, 0.25, 0.0]
    assert depth["sessions_reaching"].to_list() == [4, 3, 2, 0]
    assert depth["left_after_first_page"].unique().to_list() == [0.25]


@given(st.lists(st.tuples(st.integers(1, 12), st.integers(1, 12)), min_size=1, max_size=40))
def test_survival_never_grows(pairs: list[tuple[int, int]]) -> None:
    steps = [max(a, b) for a, b in pairs]
    distinct = [min(a, b) for a, b in pairs]  # páginas distintas ≤ pasos
    depth = engagement_depth(_sessions(steps, distinct, ["a"] * len(pairs)), max_position=10)
    for column in ("reach_steps", "reach_distinct_pages"):
        values = depth[column].to_list()
        assert values[0] == 1.0 and all(a >= b for a, b in itertools.pairwise(values))
    assert all(s >= d for s, d in zip(depth["reach_steps"], depth["reach_distinct_pages"], strict=True))


def test_groups_and_coverage_by_hand() -> None:
    sessions = _sessions([1, 2, 3], [1, 1, 1], ["b", "a", "b"])
    groups = session_groups(sessions, ("channel", "visit_type"))
    assert [(g.segment, g.value, g.sessions.height) for g in groups] == [
        (ALL, ALL, 3), ("channel", "a", 1), ("channel", "b", 2), ("visit_type", "new", 3),
    ]  # fmt: skip
    coverage = Coverage("j", min_sessions=2)
    out = per_group("depth", groups, coverage, lambda g: engagement_depth(g.sessions, 1))
    assert out.select("segment", "segment_value").rows() == [(ALL, ALL), ("channel", "b"), ("visit_type", "new")]
    assert out.columns[:3] == ["journey_id", "segment", "segment_value"]
    frame = coverage.frame()
    skipped = frame.filter(pl.col("status") == "skipped")
    assert skipped.select("segment_value", "reason").rows() == [("a", "1 sessions < min_segment_sessions 2")]
    assert frame.height == len(groups)


def test_all_always_runs_even_below_the_minimum() -> None:
    groups = session_groups(_sessions([1], [1], ["a"]), ("channel",))
    coverage = Coverage("j", min_sessions=1000)
    assert [g.segment for g in coverage.included("depth", groups)] == [ALL]


def test_synthetic_configs_lower_the_minimum_but_not_the_default() -> None:
    assert ThresholdsConfig().min_segment_sessions == 1000


@pytest.mark.parametrize("name", JOURNEYS)
def test_journeys_depth_and_coverage(runs: dict[str, Run], name: str) -> None:
    run = runs[name]
    assert run.journey.config.thresholds.min_segment_sessions == 300
    coverage = run.friction.segment_coverage.filter(pl.col("analysis") == "engagement_depth")
    window = run.build.window_sessions(run.journey.config.analysis.window_days)
    included = coverage.filter(pl.col("status") == "included")
    assert (coverage.filter(pl.col("status") == "skipped")["sessions"] < 300).all()
    assert (included.filter(pl.col("segment") != ALL)["sessions"] >= 300).all()
    for segment in run.journey.derived.segments_all:  # cada segmento reparte todas las sesiones
        assert coverage.filter(pl.col("segment") == segment)["sessions"].sum() == window.height
    depth = run.friction.engagement_depth
    assert depth.select("segment", "segment_value").unique().height == included.height
    everyone = depth.filter((pl.col("segment") == ALL) & (pl.col("k") == 2))
    assert everyone["sessions_reaching"][0] == int((window["n_steps"] >= 2).sum())
    assert (depth.filter(pl.col("k") == 1)["reach_steps"] == 1.0).all()


def test_outcome_summary_by_hand() -> None:
    sessions = pl.DataFrame({"n_steps": [1, 2, 3, 5], "achieved_primary_goal": [0, 0, 1, 1]})
    row = outcome_summary(sessions, has_goal=True).row(0, named=True)
    assert (row["sessions"], row["goal_sessions"], row["goal_rate"], row["multipage_sessions"]) == (4, 2, 0.5, 3)
    assert (row["goal_ci_low"], row["goal_ci_high"]) == tuple(round(x, 10) for x in wilson(2, 4))
    assert row["multipage_rate"] == 0.75
    no_goal = outcome_summary(sessions, has_goal=False).row(0, named=True)
    assert [no_goal[c] for c in ("goal_sessions", "goal_rate", "goal_ci_low", "goal_ci_high")] == [None] * 4
