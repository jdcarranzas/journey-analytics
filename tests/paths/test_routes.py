"""Clave de ruta, metas y grupos de Paths (JA-33)."""

from __future__ import annotations

import polars as pl
import pytest

from ja.config import ConfigError, load_config
from ja.config.models import PathGroupingConfig
from ja.friction.groups import Coverage, session_groups
from ja.paths.routes import FUNNEL_ONLY, session_routes
from tests.friction.test_edges_funnels import _paths
from tests.paths.conftest import JOURNEYS, Run

PLAIN = PathGroupingConfig()


def _routes(
    *paths: str, goal: str = "", exclude: str = "", grouping: PathGroupingConfig = PLAIN
) -> list[tuple[object, ...]]:
    return session_routes(_paths(*paths), list(goal), list(exclude), grouping).drop("user_id", "session_id").rows()


def test_grouping_collapses_the_repeats_it_creates() -> None:
    # X e Y son «T»: A X Y B X → A › T › B › T; el comportamiento usa los nodos originales (X se repite)
    topics = PathGroupingConfig(map={"X": "T", "Y": "T"})
    assert _routes("AXYBX", grouping=topics) == [("A › T › B › T", 4, 5, 1, 0)]
    others = PathGroupingConfig(map={"X": "T"}, unmapped_label="Rest")
    assert _routes("ABXC", grouping=others) == [("Rest › T › Rest", 3, 4, 0, 0)]


def test_long_routes_end_in_ellipsis() -> None:
    three = PathGroupingConfig(max_steps=3)
    assert _routes("ABC", "ABCAB", grouping=three) == [("A › B › C", 3, 3, 0, 0), ("A › B › C › …", 4, 5, 2, 0)]


def test_primary_goal_keeps_only_discovery() -> None:
    # la ruta se corta en la meta G y no incluye el muro W ni el formulario F
    assert _routes("ABWFGC", goal="G", exclude="GWF") == [("A › B", 2, 2, 0, 0)]
    # A W A: sin el muro queda un solo paso en A, sin vuelta
    assert _routes("AWAB", goal="G", exclude="GWF") == [("A › B", 2, 2, 0, 0)]
    assert _routes("ABAB", goal="G", exclude="GWF") == [("A › B › A › B", 4, 4, 2, 2)]


def test_sessions_without_discovery() -> None:
    assert _routes("WFG", "G", goal="G", exclude="GWF") == [(FUNNEL_ONLY, 0, 0, 0, 0)] * 2


def test_groups_of_a_flag_and_coverage_stage() -> None:
    sessions = pl.DataFrame({"achieved_primary_goal": [1, 0, None, 0]}, schema={"achieved_primary_goal": pl.Int8})
    groups = session_groups(sessions, ("achieved_primary_goal",))
    assert [(g.segment, g.value, g.sessions.height) for g in groups] == [
        ("ALL", "ALL", 4), ("achieved_primary_goal", "0", 2), ("achieved_primary_goal", "1", 1),
    ]  # fmt: skip
    coverage = Coverage("t", 2, "paths")
    assert [g.value for g in coverage.included("x", groups)] == ["ALL", "0"]
    assert coverage.frame()["stage"].unique().to_list() == ["paths"]


def test_unknown_extra_segment_is_a_config_error() -> None:
    goal = {"name": "back", "label": "Back", "type": "return", "extra_segments": ["achievd"]}
    with pytest.raises(ConfigError, match="achievd"):
        load_config("configs/guia.json", [{"goals": [goal]}])


@pytest.mark.parametrize("name", JOURNEYS)
def test_journeys_goals(runs: dict[str, Run], name: str) -> None:
    run = runs[name]
    window = run.build.window_sessions(90)
    for goal in run.goals.values():
        everyone = goal.groups[0].sessions
        assert everyone["path_key"].null_count() == 0 and everyone["route_steps"].max() <= 7  # type: ignore[operator]
        if goal.config.type == "return":
            assert everyone.height == window[f"returned__{goal.name}"].is_not_null().sum() < window.height
            assert FUNNEL_ONLY not in everyone["path_key"]
        else:
            assert everyone.height == window.height
    segments = {name: {g.segment for g in goal.groups} for name, goal in run.goals.items()}
    if name == "eventos":
        assert segments["return_30d"] - segments["registration"] == {"achieved_primary_goal"}
