"""Engagement por posición (JA-22): estandarización indirecta, IC de Poisson y lectura."""

from __future__ import annotations

import polars as pl
import pytest

from ja.friction.engagement import engagement_by_position, engagement_index
from ja.friction.groups import ALL
from ja.stats import poisson_ci
from tests.friction.conftest import JOURNEYS, Run


def test_poisson_ci_by_hand() -> None:
    # Garwood: k = 0 → (0, −ln(0.025)) = (0, 3.6889); k = 10 → (4.7954, 18.3904)
    assert poisson_ci(0) == (0.0, pytest.approx(3.6889, abs=1e-4))
    assert poisson_ci(10) == (pytest.approx(4.7954, abs=1e-4), pytest.approx(18.3904, abs=1e-4))
    with pytest.raises(ValueError):
        poisson_ci(-1)


def _cells(cells: list[tuple[str, int, int, int]]) -> tuple[pl.DataFrame, pl.DataFrame]:
    """(página, posición, visitas, continúan) → `runs` y `sessions`, una sesión por visita."""
    runs: list[dict[str, object]] = []
    for state, position, visits, continues in cells:
        for i in range(visits):
            runs.append({"user_id": "u", "session_id": f"{state}{position}-{i}", "state": state,
                         "run_idx": position, "is_exit_run": i >= continues})  # fmt: skip
    frame = pl.DataFrame(runs)
    sessions = frame.select(
        "user_id", "session_id", (pl.col("run_idx") + (~pl.col("is_exit_run")).cast(pl.Int64)).alias("n_steps")
    )
    return frame, sessions


def test_indirect_standardization_by_hand() -> None:
    # paso 1: A 3/4, B 3/6 → base 0.6 · paso 2: A 1/5, B 4/5 → base 0.5
    # A: 4 observadas ÷ (4·0.6 + 5·0.5 = 4.9) · B: 7 ÷ (6·0.6 + 5·0.5 = 6.1)
    runs, sessions = _cells([("A", 1, 4, 3), ("B", 1, 6, 3), ("A", 2, 5, 1), ("B", 2, 5, 4)])
    cells = engagement_by_position(runs, sessions, max_position=10, min_visits=5)
    assert cells.filter(pl.col("position") == 1)["base_continuation_rate"].unique().to_list() == [pytest.approx(0.6)]
    a1 = cells.filter((pl.col("state") == "A") & (pl.col("position") == 1)).to_dicts()[0]
    assert (a1["continuation_vs_base_pts"], a1["expected_continuations"]) == (pytest.approx(15.0), pytest.approx(2.4))
    assert a1["low_confidence"]  # 4 < 5
    index = {r["state"]: r for r in engagement_index(cells, skip=[]).to_dicts()}
    assert index["A"]["engagement_index"] == pytest.approx(4 / 4.9)
    assert index["B"]["engagement_index"] == pytest.approx(7 / 6.1)
    assert index["A"]["engagement_reading"] == "typical"  # pocos datos: el IC cruza 1


def test_page_that_always_continues_at_a_low_base_position_is_above() -> None:
    runs, sessions = _cells([("P", 3, 40, 40), ("Q", 3, 400, 40)])
    index = {r["state"]: r for r in engagement_index(engagement_by_position(runs, sessions, 10, 30), []).to_dicts()}
    assert (index["P"]["engagement_reading"], index["Q"]["engagement_reading"]) == ("above", "below")
    assert index["Q"]["below_expected"] and not index["P"]["below_expected"]


def test_positions_beyond_max_and_start_nodes_are_left_out() -> None:
    runs, sessions = _cells([("A", 1, 10, 5), ("S", 1, 10, 5), ("A", 4, 10, 5)])
    cells = engagement_by_position(runs, sessions, max_position=3, min_visits=1)
    assert cells["position"].max() == 1
    index = engagement_index(cells, skip=["S"])
    assert index["state"].to_list() == ["A"]


@pytest.mark.parametrize("name", JOURNEYS)
def test_journeys_engagement(runs: dict[str, Run], name: str) -> None:
    run = runs[name]
    config = run.journey.config.engagement
    cells = run.friction.engagement_by_position
    assert cells["position"].is_between(1, config.max_position).all()
    assert (cells["low_confidence"] == (cells["visits"] < config.min_position_visits)).all()
    everyone = cells.filter(pl.col("segment") == ALL)
    # en cada posición, las esperadas suman lo observado (la base es el promedio de esa misma posición)
    for position in everyone.partition_by("position"):
        observed = (position["continuation_rate"] * position["visits"]).sum()
        assert position["expected_continuations"].sum() == pytest.approx(observed)
    steps = run.friction.step_metrics.filter(pl.col("segment") == ALL)
    start = set(run.journey.config.sessions.start_at)
    assert steps.filter(pl.col("state").is_in(start))["engagement_index"].is_null().all()
    assert (steps["below_expected"].fill_null(False) == (steps["engagement_reading"] == "below").fill_null(False)).all()
