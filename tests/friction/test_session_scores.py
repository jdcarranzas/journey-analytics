"""Scores por sesión (JA-30)."""

from __future__ import annotations

import polars as pl
import pytest

from ja.friction.loops import session_friction
from ja.friction.scores import events_scored
from ja.friction.session_scores import session_scores
from tests.friction.conftest import JOURNEYS, Run
from tests.friction.test_markov import GOAL
from tests.friction.test_scores import _models, _runs


def test_one_session_that_reaches_the_goal_and_one_that_does_not() -> None:
    # s0: A → B → F → D → F → G → E (llega en el paso 6) · s1: A → B (no llega) · s2: F (entra por el embudo)
    runs = _runs("ABFDFGE", "AB", "F")
    goal_step = pl.col("run_idx").filter(pl.col("state") == "G").min()
    sessions = runs.group_by("user_id", "session_id", maintain_order=True).agg(
        pl.col("run_start_ts").first().alias("session_start"),
        pl.len().cast(pl.Int64).alias("n_steps"),
        pl.col("state").n_unique().cast(pl.Int64).alias("n_distinct_states"),
        (pl.col("state") == "G").any().cast(pl.Int8).alias("achieved_primary_goal"),
        goal_step.alias("outcome__goal__step"),
    )
    scored = events_scored(runs, _models(runs, GOAL, ["F", "G"], 1), ["G"], ["F", "G"])
    friction = session_friction(runs, sessions, "goal")
    s0, s1, s2 = session_scores(scored, sessions, friction).to_dicts()
    # Cadena con todos los pares: (Start,A) y (A,B) llegan 1 de 2; (B,F), (F,D) y (D,F), siempre; (Start,F), nunca
    assert (s0["n_steps"], s0["distinct_pages"], s0["achieved"]) == (7, 6, 1)
    assert s0["max_intent_pre_goal"] == pytest.approx(1.0) and s0["high_intent_session"]  # base 1/3 → umbral 2/3
    assert (s0["max_intent_discovery"], s0["max_intent_discovery_page"]) == (pytest.approx(1.0), "D")
    # antes del embudo: A y B empatan en 1/2 → la primera visitada
    assert (s0["max_intent_pre_funnel"], s0["max_intent_pre_funnel_page"]) == (pytest.approx(0.5), "A")
    # pre-meta: A 0, (A,B) 1/2, (B,F) 0, (F,D) 0, (D,F) 0 → 1/10
    assert s0["avg_drop_off_risk_pre_goal"] == pytest.approx(0.1)
    assert (s0["arrivals"], s0["arrivals_pre_goal"], s0["session_friction_score"]) == (6, 4, pytest.approx(1 / 6))
    assert (s1["achieved"], s1["max_intent_pre_goal"], s1["high_intent_session"]) == (0, pytest.approx(0.5), False)
    assert s1["max_intent_discovery"] == s1["max_intent_pre_funnel"] == pytest.approx(0.5)
    assert s1["avg_drop_off_risk_pre_goal"] == pytest.approx(0.25)
    # entra por el embudo: no hay pasos de descubrimiento ni antes del embudo
    assert s2["max_intent_pre_goal"] == 0.0 and s2["session_friction_score"] is None
    assert s2["max_intent_discovery"] is None and s2["max_intent_pre_funnel_page"] is None


@pytest.mark.parametrize("name", JOURNEYS)
def test_journeys_session_scores(runs: dict[str, Run], name: str) -> None:
    run = runs[name]
    table = run.friction.session_scores
    window = run.build.window_sessions(run.journey.config.analysis.window_days)
    key = ["user_id", "session_id"]
    assert table.select(key).equals(window.select(key).sort(key))
    # reusa `session_friction`: mismas llegadas y misma fricción
    same = table.join(run.friction.session_friction, on=key, suffix="_f")
    assert same.height == table.height
    assert same["arrivals"].equals(same["arrivals_f"], check_names=False)
    assert same["session_friction_score"].equals(same["session_friction_score_f"], null_equal=True, check_names=False)
    assert same["arrivals_pre_goal"].equals(same["pre_goal_arrivals"], null_equal=True, check_names=False)
    if run.journey.config.primary_goal() is None:
        empty = [c for c in table.columns if c.startswith(("max_intent", "high_intent", "avg_drop", "achieved"))]
        assert len(empty) == 8 and all(table[c].is_null().all() for c in empty)
    else:
        assert (table["max_intent_discovery"] <= table["max_intent_pre_goal"]).drop_nulls().all()
        assert (table["max_intent_pre_funnel"] <= table["max_intent_discovery"]).drop_nulls().all()
    assert table["max_engagement_score"].null_count() < table.height
