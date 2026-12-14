"""Scores por paso (JA-29)."""

from __future__ import annotations

import polars as pl
import pytest

from ja.friction.engagement import engagement_by_position
from ja.friction.friction import arrivals, page_friction
from ja.friction.groups import ALL
from ja.friction.markov import Terminals, chain_steps, fit_chain, observed, page_absorption
from ja.friction.markov_path import fit_path_model
from ja.friction.scores import ScoreModels, events_scored
from tests.friction.conftest import JOURNEYS, Run
from tests.friction.test_edges_funnels import _paths
from tests.friction.test_markov import GOAL


def _models(runs: pl.DataFrame, terminals: Terminals, structural: list[str], min_visits: int) -> ScoreModels:
    steps = chain_steps(runs, terminals)
    sessions = runs.group_by("user_id", "session_id").agg(pl.len().alias("n_steps"))
    return ScoreModels(
        path=fit_path_model(steps, terminals, min_visits),
        pages=page_absorption(fit_chain(steps, terminals)),
        positions=engagement_by_position(runs, sessions, max_position=3, min_visits=1),
        terminals=terminals,
        base_goal=observed(steps, terminals)[0],
        base_friction=page_friction(arrivals(runs), structural)["base_friction"][0],
        min_visits=min_visits,
    )


def _runs(*paths: str) -> pl.DataFrame:
    last = pl.col("run_idx").max().over("user_id", "session_id")
    return _paths(*paths).with_columns((pl.col("run_idx") == last).alias("is_exit_run"))


def test_two_sessions_by_hand() -> None:
    # s0: A → B → A → F → G → A (llega) · s1: A → B (no llega). Umbral 1: todos los pares valen por sí mismos.
    runs = _runs("ABAFGA", "AB")
    scored = events_scored(runs, _models(runs, GOAL, ["F", "G"], 1), ["G"], ["F", "G"])
    s0 = scored.filter(pl.col("session_id") == "s0")
    # (Start,A) y (A,B): 1 de 2 llega. (B,A), (A,F) y la meta: seguro. (G,A) no se vio antes de la meta: backoff de A,
    # que va a (A,B) 2 de 3 veces y a F 1 de 3: 2/3·1/2 + 1/3 = 2/3
    assert s0["intent_score"].to_list() == pytest.approx([1 / 2, 1 / 2, 1, 1, 1, 2 / 3])
    assert s0["intent_path_level"].to_list() == ["pair", "pair", "pair", "pair", None, "backoff"]
    assert s0["high_intent_flag"].to_list() == [False, False, True, True, True, False]  # base 1/2 → umbral 1
    # (A,B): 1 de 2 sale; (G,A): su única visita sale
    assert s0["drop_off_risk"].to_list() == pytest.approx([0, 1 / 2, 0, 0, 0, 1])
    # G: lo siguiente es A, ya vista
    assert s0["friction_risk"].to_list() == pytest.approx([0, 1 / 2, 0, 0, 1, 0])
    # contenido: llegadas a B (2), A (2); 1 de 4 vuelve → típica 1/4
    assert s0["friction_risk_band"].to_list() == ["Low", "High", "Low", "Low", "High", "Low"]
    assert s0["engagement_score"].to_list()[2:5] == [pytest.approx(1.0), pytest.approx(0.0), None]
    assert s0["continuation_prob"].to_list() == [1.0, 0.5, 1.0, None, None, None]  # posiciones 1 a 3
    assert s0["is_revisit"].to_list() == [False, False, True, False, False, True]
    assert s0["is_bounce_back"].to_list() == [False, False, True, False, False, False]
    assert s0["is_backtrack_next"].to_list() == [False, True, False, False, True, False]
    assert s0["is_goal_step"].to_list() == [False] * 4 + [True, False]
    assert s0["is_structural"].to_list() == [False, False, False, True, True, False]
    assert s0["after_goal"].to_list() == [False] * 5 + [True]
    assert s0["before_funnel"].to_list() == [True, True, True, False, False, False]
    assert scored.filter(pl.col("session_id") == "s1")["before_funnel"].to_list() == [True, True]


def test_rare_pairs_use_the_page_rate() -> None:
    # B desde A (3 visitas): 1 sale · B desde C (1 visita, bajo el umbral): usa las 4 visitas de B, 2 salen
    runs = _runs("ABx", "ABx", "AB", "CB")
    scored = events_scored(runs, _models(runs, GOAL, [], 2), ["G"], [])
    risk = {(p, s): v for p, s, v in scored.select("prev_state", "state", "drop_off_risk").rows()}
    assert risk["A", "B"] == pytest.approx(1 / 3) and risk["C", "B"] == pytest.approx(1 / 2)


def test_without_goal_intent_is_null() -> None:
    runs = _runs("ABA", "AB")
    scored = events_scored(runs, _models(runs, Terminals({}, None), [], 1), None, [])
    empty = ["intent_score", "intent_score_page", "intent_path_level", "high_intent_flag", "is_goal_step",
             "after_goal", "before_funnel"]  # fmt: skip
    assert all(scored[c].is_null().all() for c in empty)
    assert scored["engagement_score"].null_count() == 0


@pytest.mark.parametrize("name", JOURNEYS)
def test_journeys_events_scored(runs: dict[str, Run], name: str) -> None:
    run = runs[name]
    scored = run.friction.events_scored
    window = run.build.window_sessions(run.journey.config.analysis.window_days)
    assert scored.height == window["n_steps"].sum()
    assert not scored.select("user_id", "session_id", "step_position").is_duplicated().any()
    for column in ("intent_score", "intent_score_page", "drop_off_risk", "friction_risk", "continuation_prob"):
        assert scored[column].drop_nulls().is_between(0, 1).all()
    assert scored["drop_off_risk"].null_count() == scored["friction_risk"].null_count() == 0
    has_goal = run.journey.config.primary_goal() is not None
    assert scored["intent_score"].is_null().all() != has_goal
    # el score de la página es el de `step_metrics` en ALL: un solo modelo para todas las sesiones
    steps = run.friction.step_metrics.filter(pl.col("segment") == ALL).select("state", "p_goal")
    joined = scored.join(steps, on="state")
    assert (joined["intent_score_page"].eq_missing(joined["p_goal"])).all()
