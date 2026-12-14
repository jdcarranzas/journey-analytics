"""Cadena de Markov absorbente de primer orden (JA-25)."""

from __future__ import annotations

import numpy as np
import polars as pl
import pytest

from ja.friction.groups import ALL
from ja.friction.markov import (
    MarkovCheckError,
    Terminals,
    chain_steps,
    check_chain,
    fit_chain,
    markov_absorption,
    observed,
    page_absorption,
)
from ja.stats import absorption
from tests.friction.conftest import JOURNEYS, Run
from tests.friction.test_edges_funnels import _paths

GOAL = Terminals({"G": "Goal", "T": "Other"}, "Goal")


def test_three_page_chain_by_hand() -> None:
    # A → B (2 de 3) o sale; B → A (1 de 3), G (1 de 3) o sale; C solo sale; Start → A (2/4), B (1/4), C (1/4)
    # Q(A,B) = 2/3, Q(B,A) = 1/3 → N = 1/(1 − 2/9)·[[1, 2/3], [1/3, 1]] = [[9/7, 6/7], [3/7, 9/7]]
    # p_goal(A) = 6/7·1/3 = 2/7 · p_goal(B) = 9/7·1/3 = 3/7 · pasos(A) = 15/7 · pasos(B) = 12/7
    steps = chain_steps(_paths("ABG", "ABA", "B", "C"), GOAL)
    chain = fit_chain(steps, GOAL)
    check_chain(chain, steps, "test")
    pages = {r["state"]: r for r in page_absorption(chain).to_dicts()}
    assert [pages[s]["p_goal"] for s in "ABC"] == [pytest.approx(2 / 7), pytest.approx(3 / 7), 0.0]
    assert [pages[s]["expected_steps"] for s in "ABC"] == [pytest.approx(15 / 7), pytest.approx(12 / 7), 1.0]
    assert pages["A"]["expected_remaining_steps"] == pytest.approx(8 / 7)
    # Start: 2/4·2/7 + 1/4·3/7 = 1/4 (1 de 4 sesiones llega); pasos = 1/4·(2·15/7 + 12/7 + 1) = 7/4
    assert chain.states[0] == "Start"
    assert chain.probs[0, 0] == pytest.approx(1 / 4) and chain.steps[0] == pytest.approx(7 / 4)


def test_session_is_cut_at_its_first_absorbing_state() -> None:
    # la primera llega a T antes que a G: no cuenta como meta; lo que sigue a la meta tampoco entra
    steps = chain_steps(_paths("ATBG", "AGZ"), GOAL)
    assert steps["state"].to_list() == ["A", "T", "A", "G"]
    assert observed(steps, GOAL) == (0.5, 1.0)
    pages = {r["state"]: r for r in page_absorption(fit_chain(steps, GOAL)).to_dicts()}
    assert set(pages) == {"A", "G", "T"}  # B y Z solo aparecen después del corte: sin estimación
    assert (pages["G"]["p_goal"], pages["T"]["p_other_terminal"]) == (1.0, 1.0)
    assert pages["G"]["expected_steps"] is None


def test_without_goal_p_goal_is_null() -> None:
    terminals = Terminals({}, None)
    steps = chain_steps(_paths("AB", "A"), terminals)
    chain = fit_chain(steps, terminals)
    check_chain(chain, steps, "test")
    assert page_absorption(chain)["p_goal"].is_null().all()
    assert markov_absorption(chain)["terminal"].unique().to_list() == ["Exit site"]


def test_check_fails_with_group_and_both_values() -> None:
    steps = chain_steps(_paths("ABG", "AB"), GOAL)
    other = chain_steps(_paths("ABG", "AB", "A"), GOAL)
    with pytest.raises(MarkovCheckError, match=r"channel = web.*p_goal\(Start\) = 0\.5.*observado = 0\.333"):
        check_chain(fit_chain(steps, GOAL), other, "channel = web")


def test_absorption_matches_the_fundamental_matrix() -> None:
    rng = np.random.default_rng(1)
    moves, absorbed = rng.integers(0, 50, (12, 12)), rng.integers(1, 9, (12, 3))
    probs, steps = absorption(moves, absorbed, np.ones(12))
    total = moves.sum(axis=1) + absorbed.sum(axis=1)
    fundamental = np.linalg.inv(np.eye(12) - moves / total[:, None])
    assert np.allclose(probs, fundamental @ (absorbed / total[:, None]), atol=1e-12)
    assert np.allclose(steps, fundamental.sum(axis=1), atol=1e-11)


def test_absorption_rejects_chains_that_never_end() -> None:
    with pytest.raises(ValueError, match="nunca llegan"):
        absorption(np.array([[0, 1], [1, 0]]), np.zeros((2, 1), dtype=np.int64), np.ones(2))
    with pytest.raises(ValueError, match="sin transiciones"):
        absorption(np.zeros((1, 1), dtype=np.int64), np.zeros((1, 1), dtype=np.int64), np.ones(1))


@pytest.mark.parametrize("name", JOURNEYS)
def test_journeys_absorption(runs: dict[str, Run], name: str) -> None:
    run = runs[name]
    steps = run.friction.step_metrics
    total = steps["p_goal"].fill_null(0) + steps["p_other_terminal"] + steps["p_exit"]
    assert total.null_count() == 0 and ((total - 1).abs() < 1e-9).all()
    has_goal = run.journey.config.primary_goal() is not None
    assert steps["p_goal"].is_null().all() != has_goal
    table = run.friction.markov_absorption
    sums = table.group_by("segment", "segment_value", "state").agg(pl.col("prob").sum())
    assert ((sums["prob"] - 1).abs() < 1e-9).all()
    assert table.filter((pl.col("segment") == ALL) & (pl.col("state") == "Start")).height > 0
    everyone = steps.filter(pl.col("segment") == ALL)
    by_page = dict(everyone.select("state", "expected_remaining_steps").rows())
    cells = run.friction.engagement_by_position.filter(pl.col("segment") == ALL)
    assert all(by_page[s] == v for s, v in cells.select("state", "expected_remaining_steps").rows())
