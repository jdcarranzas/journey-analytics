"""Validación del score fuera de muestra (JA-31)."""

from __future__ import annotations

from datetime import date, datetime

import polars as pl
import pytest

from ja.friction.validation import cutoff_of, intent_validation
from tests.friction.conftest import JOURNEYS, Run

CUTOFF = datetime(2026, 7, 9)


def test_cutoff_is_the_start_of_the_last_fifth_of_days() -> None:
    assert cutoff_of(date(2026, 5, 3), date(2026, 7, 31)) == datetime(2026, 7, 14)  # 90 días → 18
    assert cutoff_of(date(2026, 7, 1), date(2026, 7, 11)) == CUTOFF  # 11 días → 2.2 → 3


def _steps(scores: list[tuple[int, int, float, float, bool, bool]]) -> tuple[pl.DataFrame, pl.DataFrame]:
    """(día, llega, intent, intent de la página, es de la meta, antes del embudo): un paso por sesión."""
    rows = [
        {"user_id": "u", "session_id": f"s{i}", "step_position": 1, "intent_score": path, "intent_score_page": page,
         "is_goal_step": goal, "after_goal": False, "before_funnel": before}
        for i, (_, _, path, page, goal, before) in enumerate(scores)
    ]  # fmt: skip
    sessions = [
        {"user_id": "u", "session_id": f"s{i}", "session_start": datetime(2026, 7, day), "achieved_primary_goal": label}
        for i, (day, label, *_) in enumerate(scores)
    ]
    return pl.DataFrame(rows), pl.DataFrame(sessions)


def test_perfect_score_is_1_and_constant_score_is_one_half() -> None:
    # `path` separa perfecto y `page` es constante; dentro de muestra (días 1–8), `path` acierta la mitad
    scored, sessions = _steps(
        [(1, 1, 0.5, 0.2, False, True), (2, 0, 0.5, 0.2, False, True), (8, 0, 0.1, 0.2, False, False),
         (9, 1, 0.9, 0.2, False, True), (10, 0, 0.1, 0.2, False, True), (11, 0, 0.3, 0.2, False, True)]
    )  # fmt: skip
    rows = {(r["scope"], r["model"]): r for r in intent_validation(scored, sessions, CUTOFF).to_dicts()}
    assert len(rows) == 6
    main = rows["pre_funnel", "path"]
    assert (main["auc_out_of_sample"], main["auc_in_sample"]) == (1.0, 0.5)
    assert (main["train_sessions"], main["test_sessions"], main["cutoff"]) == (2, 3, CUTOFF)
    assert rows["pre_funnel", "page"]["auc_out_of_sample"] == 0.5
    # la del día 8 no tiene pasos antes del embudo: cuenta en `pre_goal`, no en `pre_funnel`
    assert rows["pre_goal", "path"]["train_sessions"] == 3
    assert rows["pre_goal", "path"]["auc_in_sample"] == pytest.approx(0.75)  # gana 1, empata 1
    assert "funnel steps" in rows["pre_goal", "page"]["note"]


def test_the_goal_step_never_scores_itself() -> None:
    scored, sessions = _steps([(9, 1, 1.0, 1.0, True, False), (10, 0, 0.1, 0.2, False, True)])
    table = intent_validation(scored, sessions, CUTOFF)
    assert set(table["test_sessions"]) == {1} and table["auc_out_of_sample"].is_null().all()


@pytest.mark.parametrize("name", JOURNEYS)
def test_journeys_intent_validation(runs: dict[str, Run], name: str) -> None:
    run = runs[name]
    table = run.friction.intent_validation
    if run.journey.config.primary_goal() is None:
        assert table is None
        return
    assert table is not None
    assert table["cutoff"].unique().to_list() == [datetime(2026, 7, 14)]
    aucs = {(r["scope"], r["model"]): r["auc_out_of_sample"] for r in table.to_dicts()}
    assert aucs["pre_funnel", "path"] > 0.5
