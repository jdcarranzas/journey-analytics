"""Cadena de Markov con memoria y backoff (JA-26)."""

from __future__ import annotations

import polars as pl
import pytest

from ja.friction.groups import ALL
from ja.friction.markov import chain_steps, fit_chain, observed, page_absorption
from ja.friction.markov_path import fit_path_model
from tests.friction.conftest import JOURNEYS, Run
from tests.friction.test_edges_funnels import _paths
from tests.friction.test_markov import GOAL


def test_pair_and_backoff_by_hand() -> None:
    # D desde B (3 visitas): 2 llegan a G y 1 sale → par, 2/3. D desde C (1 visita): sale → backoff, con las 4: 2/4.
    steps = chain_steps(_paths("BDG", "BDG", "BD", "CD"), GOAL)
    model = fit_path_model(steps, GOAL, min_visits=2)
    rows = {(r["prev_state"], r["state"]): r for r in model.pairs.to_dicts()}
    assert (rows["B", "D"]["level"], rows["B", "D"]["pair_visits"]) == ("pair", 3)
    assert rows["B", "D"]["p_goal"] == pytest.approx(2 / 3)
    assert (rows["C", "D"]["level"], rows["C", "D"]["pair_visits"]) == ("backoff", 1)
    assert rows["C", "D"]["p_goal"] == pytest.approx(2 / 4)
    assert rows["Start", "B"]["p_goal"] == pytest.approx(2 / 3)  # de B siempre se va a (B, D)
    assert rows["Start", "B"]["expected_steps"] == pytest.approx(2.0)
    assert dict(model.pages.select("state", "p_goal").rows())["D"] == pytest.approx(2 / 4)


@pytest.mark.parametrize("name", JOURNEYS)
def test_extremes_on_real_runs(runs: dict[str, Run], name: str) -> None:
    run = runs[name]
    goal = run.journey.config.primary_goal()
    by_node = {n: label for label, nodes in run.journey.derived.terminals.items() for n in nodes}
    terminals = type(GOAL)(by_node, goal.label if goal else None)
    sessions = run.build.window_sessions(run.journey.config.analysis.window_days).head(1500)
    steps = chain_steps(run.build.runs.join(sessions, on=["user_id", "session_id"], how="semi"), terminals)
    # todo en backoff = primer orden
    backoff = fit_path_model(steps, terminals, min_visits=10**9)
    assert set(backoff.pairs["level"]) == {"backoff"}
    first = page_absorption(fit_chain(steps, terminals)).drop_nulls("expected_steps")
    joined = backoff.pages.join(first, on="state", suffix="_first")
    assert joined.height == backoff.pages.height == first.height
    assert ((joined["expected_steps"] - joined["expected_steps_first"]).abs() < 1e-9).all()
    if goal is not None:
        assert ((joined["p_goal"] - joined["p_goal_first"]).abs() < 1e-9).all()
    # todos los pares completos = la tasa observada
    full = fit_path_model(steps, terminals, min_visits=1)
    assert set(full.pairs["level"]) == {"pair"}
    rate, _ = observed(steps, terminals)
    assert full.start_p_goal == (None if rate is None else pytest.approx(rate, abs=1e-9))


@pytest.mark.parametrize("name", JOURNEYS)
def test_journeys_path_states(runs: dict[str, Run], name: str) -> None:
    run = runs[name]
    table = run.friction.markov_path_states
    minimum = run.journey.config.thresholds.min_path_visits
    assert ((table["level"] == "pair") == (table["pair_visits"] >= minimum)).all()
    assert set(table.filter(pl.col("segment") == ALL)["level"]) == {"pair", "backoff"}
    assert table["p_goal"].is_null().all() == (run.journey.config.primary_goal() is None)
