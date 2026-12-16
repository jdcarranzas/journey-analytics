"""Ranking de rutas (`path_summary`, JA-34)."""

from __future__ import annotations

import math
from typing import Any

import polars as pl
import pytest

from ja.config.models import ThresholdsConfig
from ja.friction.groups import ALL
from ja.paths.entropy import path_entropy
from ja.paths.routes import FUNNEL_ONLY
from ja.paths.summary import path_summary, terciles
from ja.stats import wilson
from tests.paths.conftest import JOURNEYS, Run

ANY = ThresholdsConfig(min_sessions=1, min_users=1)
GOAL_TABLES = ("path_summary", "path_entropy", "attribution")  # page_value no va por meta
NO_LOOPS = {"path_steps": 1, "path_revisits": 0, "path_pingpong": 0}


def _sessions(*routes: tuple[str, int, int, int]) -> pl.DataFrame:
    """(ruta, pasos, sesiones, cuántas logran); un usuario por sesión, salvo en rutas que empiezan con «u:»."""
    rows: list[dict[str, object]] = []
    for key, steps, n, wins in routes:
        for i in range(n):
            user = "same" if key.startswith("u:") else f"{key}/{i}"
            rows.append({"user_id": user, "path_key": key, "route_steps": steps, "reached": i < wins, **NO_LOOPS})
    return pl.DataFrame(rows)


def _rows(table: pl.DataFrame) -> dict[str, dict[str, Any]]:
    return {r["path_key"]: r for r in table.to_dicts()}


def test_a_small_lucky_route_does_not_beat_a_large_solid_one() -> None:
    table = _rows(path_summary(_sessions(("small", 1, 5, 5), ("large", 2, 1000, 700), ("rest", 2, 995, 0)), ANY))
    assert table["small"]["goal_rate"] == 1.0 > table["large"]["goal_rate"]
    assert table["small"]["ci_low"] == pytest.approx(wilson(5, 5)[0]) and table["small"]["ci_low"] < 0.6
    assert [table[k]["efficiency_rank"] for k in ("large", "small", "rest")] == [1, 2, 3]
    assert [table[k]["volume_rank"] for k in ("large", "rest", "small")] == [1, 2, 3]
    assert (table["large"]["efficiency_tier"], table["rest"]["efficiency_tier"]) == ("better", "worse")


def test_base_rates_and_funnel_only() -> None:
    sessions = _sessions(("A", 1, 10, 5), ("A › B", 2, 30, 0), ("C › D", 2, 10, 10), (FUNNEL_ONLY, 0, 50, 50))
    table = _rows(path_summary(sessions, ANY))
    assert {r["base_rate"] for r in table.values()} == {15 / 50}  # sin las 50 sesiones solo de embudo
    assert table["A"]["base_rate_same_length"] == 0.5 and table["C › D"]["base_rate_same_length"] == 10 / 40
    funnel = table[FUNNEL_ONLY]
    assert funnel["goal_rate"] == 1.0 and funnel["base_rate_same_length"] is None
    assert (funnel["efficiency_tier"], funnel["efficiency_rank"], funnel["volume_rank"]) == (None, None, None)
    assert table["A"]["efficiency_tier"] == "similar"


def test_eligibility_needs_sessions_and_users() -> None:
    # 300 sesiones de un solo usuario: no es elegible aunque tenga volumen
    sessions = _sessions(("u:one", 1, 300, 30), ("many", 1, 300, 30))
    table = _rows(path_summary(sessions, ThresholdsConfig()))
    assert (table["u:one"]["eligible"], table["u:one"]["low_confidence"]) == (False, True)
    assert table["u:one"]["efficiency_rank"] is None and table["u:one"]["volume_rank"] == 2  # empate: por nombre
    assert table["many"]["efficiency_rank"] == 1
    assert (table["u:one"]["ci_low_users"], table["u:one"]["ci_high_users"]) == pytest.approx(wilson(1, 1))


def test_zero_successes_is_not_better_than_a_zero_base() -> None:
    table = path_summary(_sessions(("A", 1, 40, 0), ("B", 1, 60, 0)), ANY)
    assert table["ci_low"].to_list() == [0.0, 0.0] and table["efficiency_tier"].to_list() == ["similar"] * 2


@pytest.mark.parametrize("name", JOURNEYS)
def test_sessions_add_up_by_goal_and_group(runs: dict[str, Run], name: str) -> None:
    run = runs[name]
    table = run.paths.path_summary
    assert table is not None
    sums = table.group_by("goal", "segment", "segment_value").agg(pl.col("sessions").sum())
    expected = {
        (goal.name, g.segment, g.value): g.sessions.height
        for goal in run.goals.values()
        for g in goal.groups
        if g.segment == ALL or g.sessions.height >= run.journey.config.thresholds.min_segment_sessions
    }
    assert {(r[0], r[1], r[2]): r[3] for r in sums.rows()} == expected
    coverage = run.paths.segment_coverage
    by_goal = coverage.filter(pl.col("analysis").str.contains("/") & ~pl.col("analysis").str.contains("bootstrap"))
    assert set(by_goal["analysis"]) == {f"{t}/{goal}" for goal in run.goals for t in GOAL_TABLES}
    assert by_goal.filter(pl.col("status") == "included").height == len(GOAL_TABLES) * len(expected)


def _behavior(*routes: tuple[str, int, int, int]) -> pl.DataFrame:
    """(ruta, sesiones, pasos, vueltas por sesión): las vueltas son revisitas y la mitad de ellas ping-pong."""
    rows = [
        {"user_id": f"{key}/{i}", "path_key": key, "route_steps": 1, "reached": False, "path_steps": steps,
         "path_revisits": loops, "path_pingpong": loops // 2}
        for key, n, steps, loops in routes
        for i in range(n)
    ]  # fmt: skip
    return pl.DataFrame(rows)


def test_terciles_by_hand() -> None:
    assert terciles([0.0, 1.0, 2.0]) == ["Low", "Medium", "High"]
    assert terciles([3.0, 0.0, 2.0, 1.0]) == ["High", "Low", "Medium", "Low"]  # cortes en el 2.º y el 3.º
    assert terciles([1.0] * 5) == ["Low"] * 5


def test_behavior_and_friction() -> None:
    table = _rows(path_summary(_behavior(("A", 2, 3, 0), ("B", 2, 5, 2), ("C", 2, 4, 4), ("D", 1, 9, 9)), ANY))
    assert (table["B"]["avg_steps"], table["B"]["avg_revisits"], table["B"]["avg_pingpong"]) == (5.0, 2.0, 1.0)
    assert (table["B"]["loops_per_session"], table["B"]["pct_with_loop"], table["A"]["pct_with_loop"]) == (
        3.0,
        1.0,
        0.0,
    )
    assert [table[k]["friction"] for k in "ABCD"] == ["Low", "Low", "Medium", "High"]
    few = path_summary(_behavior(("A", 2, 3, 0), ("B", 2, 5, 2)), ANY)
    assert few["friction"].null_count() == 2  # menos de 3 rutas elegibles
    flat = path_summary(_behavior(("A", 2, 3, 0), ("B", 2, 5, 0), ("C", 2, 4, 0)), ANY)
    assert flat["friction"].null_count() == 3  # sin variación en loops_per_session (JA-40a)


def test_entropy_by_group_by_hand() -> None:
    sessions = _sessions(("A", 1, 2, 2), ("B", 1, 2, 0), ("C", 1, 4, 0), (FUNNEL_ONLY, 0, 9, 9))
    rows = {r["group"]: r for r in path_entropy(sessions).to_dicts()}
    assert (rows["all"]["sessions"], rows["all"]["distinct_paths"]) == (8, 3)
    assert rows["all"]["entropy_bits"] == pytest.approx(1.5)  # ¼, ¼, ½
    assert rows["all"]["normalized_entropy"] == pytest.approx(1.5 / math.log2(3))
    assert rows["all"]["paths_for_80pct"] == 3
    assert (rows["achieved"]["distinct_paths"], rows["achieved"]["entropy_bits"]) == (1, 0.0)
    assert rows["not_achieved"]["paths_for_80pct"] == 2  # C (4) + B (2) = 6 de 6
    empty = path_entropy(_sessions(("A", 1, 3, 0)))
    assert empty.filter(pl.col("group") == "achieved").row(0) == ("achieved", 0, 0, None, None, None)


def test_kpi_worse_among_top_five_by_volume(runs: dict[str, Run]) -> None:
    table = runs["eventos"].paths.path_summary
    assert table is not None
    top = table.filter((pl.col("segment") == ALL) & (pl.col("goal") == "registration") & (pl.col("volume_rank") <= 5))
    assert top.height == 5 and top.filter(pl.col("efficiency_tier") == "worse").height == 4
