"""Valor de navegación (`page_value`, JA-38)."""

from __future__ import annotations

import numpy as np
import polars as pl
import pytest

from ja.friction.groups import ALL
from ja.friction.markov import MarkovCheckError, chain_steps
from ja.paths.attribution import Pages
from ja.paths.chain import Flows
from ja.paths.page_value import page_value
from ja.stats import absorption
from tests.friction.test_edges_funnels import _paths
from tests.paths.conftest import JOURNEYS, Run
from tests.paths.test_attribution import GOAL, PATHS

STATES = ["Start", "A", "B", "C"]


def _steps_without(page: str) -> float:
    """Pasos esperados desde Start quitando `page` de verdad (lo que iba a ella sale) y volviendo a resolver."""
    moves = np.zeros((4, 4), dtype=np.int64)
    ends = np.zeros((4, 2), dtype=np.int64)
    for path in PATHS:
        here = 0
        for node in path:
            if node == "G":
                ends[here, 0] += 1
                break
            moves[here, STATES.index(node)] += 1
            here = STATES.index(node)
        else:
            ends[here, 1] += 1
    gone = STATES.index(page)
    ends[:, 1] += moves[:, gone]
    moves[:, gone] = 0
    moves[gone], ends[gone] = 0, [0, 1]
    weight = np.array([0.0, 1.0, 1.0, 1.0])
    weight[gone] = 0.0  # nadie llega a ella: no suma pasos
    return float(absorption(moves, ends, weight)[1][0])


def _value(not_content: frozenset[str] = frozenset()) -> dict[str, dict[str, float]]:
    runs = _paths(*PATHS)
    steps = chain_steps(runs, GOAL)
    flows = Flows.from_steps(steps, GOAL)
    table = page_value(flows, flows.checked(steps, "test"), Pages.of(flows, runs, set(not_content), 1))
    return {r["state"]: r for r in table.to_dicts()}


def test_depth_loss_matches_removing_the_page_for_real() -> None:
    table = _value()
    # 9 pasos en páginas en 5 sesiones (A B, A B, A, B A B, C)
    assert table["A"]["expected_steps_from_start"] == pytest.approx(9 / 5)
    for page in "ABC":
        lost = 9 / 5 - _steps_without(page)
        assert table[page]["depth_loss_steps"] == pytest.approx(lost)
        assert table[page]["depth_loss_share"] == pytest.approx(lost / (9 / 5))
    assert sum(r["value_share"] for r in table.values()) == pytest.approx(1.0)
    assert _value(frozenset("C"))["C"]["value_share"] is None


def test_chain_that_does_not_match_the_observed_steps_fails_the_run() -> None:
    steps = chain_steps(_paths(*PATHS), GOAL)
    flows = Flows.from_steps(steps, GOAL)
    with pytest.raises(MarkovCheckError, match="pasos esperados"):
        flows.checked(steps.filter(pl.col("session_id") != "s4"), "test")


@pytest.mark.parametrize("name", JOURNEYS)
def test_journeys_page_value(runs: dict[str, Run], name: str) -> None:
    table = runs[name].paths.page_value
    assert table is not None and "goal" not in table.columns
    everyone = table.filter(pl.col("segment") == ALL)
    assert everyone["expected_steps_from_start"].n_unique() == 1 and everyone.height > 5
    assert (table["depth_loss_steps"] >= 0).all() and (table["depth_loss_share"] <= 1 + 1e-9).all()
    shares = table.group_by("segment", "segment_value").agg(pl.col("value_share").sum())
    assert ((shares["value_share"] - 1).abs() < 1e-9).all()
