"""A dónde va la gente después (`edges`) y embudos (`funnel_summary`), JA-23."""

from __future__ import annotations

import math

import polars as pl
import pytest

from ja.config.models import FunnelConfig
from ja.explore import run_explore
from ja.friction.edges import edges, next_steps
from ja.friction.funnels import funnel_row
from ja.friction.groups import ALL
from tests.friction.conftest import JOURNEYS, Run
from tests.friction.test_friction import runs_from


def _paths(*paths: str) -> pl.DataFrame:
    return runs_from({f"s{i}": [(p, 10 * j) for j, p in enumerate(path)] for i, path in enumerate(paths)})


def test_edges_and_next_steps_by_hand() -> None:
    table = edges(_paths("ABC", "AB", "AC", "AD"))
    a = table.filter(pl.col("src") == "A")
    assert a.select("dst", "transitions", "sessions").rows() == [("B", 2, 2), ("C", 1, 1), ("D", 1, 1)]
    assert a["prob"].to_list() == [0.5, 0.25, 0.25]
    nxt = {r["state"]: r for r in next_steps(table).to_dicts()}
    assert nxt["A"]["next_step_entropy"] == pytest.approx(1.5)  # −(½ log ½ + 2·¼ log ¼)
    assert nxt["A"]["next_step_choices"] == pytest.approx(2**1.5)
    assert (nxt["A"]["top_next_state"], nxt["A"]["top_next_share"]) == ("B", 0.5)
    assert nxt["B"]["next_step_entropy"] == 0.0 and "C" not in nxt  # C solo sale: no es origen


def test_top_next_state_ties_break_by_name() -> None:
    nxt = next_steps(edges(_paths("AZ", "AY"))).to_dicts()[0]
    assert (nxt["top_next_state"], nxt["top_next_share"]) == ("Y", 0.5)


FUNNEL = FunnelConfig(name="f", entry="E", complete="C", interrupt="W")


def test_funnel_by_hand() -> None:
    # e1: E W x C (interrumpe, completa) · e2: E W (interrumpe) · e3: E x C (sin interrupción, completa)
    # e4: E x (no completa) · e5: C E (completa antes de entrar: cuenta como "sin entrada", no como completada)
    row = funnel_row(_paths("EWxC", "EW", "ExC", "Ex", "CE"), FUNNEL)
    assert row["sessions_entry"] == 5
    assert row["completed_rate"] == pytest.approx(2 / 5)
    assert row["interrupt_next_rate"] == pytest.approx(2 / 5)
    assert row["completed_rate_if_interrupt"] == pytest.approx(1 / 2)
    assert row["completed_rate_if_no_interrupt"] == pytest.approx(1 / 3)
    assert row["sessions_completed_without_entry"] == 1


def test_funnel_without_interrupt() -> None:
    row = funnel_row(_paths("EC", "xC", "E"), FunnelConfig(name="f", entry="E", complete="C"))
    assert (row["sessions_entry"], row["completed_rate"]) == (2, 0.5)
    assert row["interrupt_next_rate"] is None and row["completed_rate_if_interrupt"] is None
    assert row["sessions_completed_without_entry"] == 1


@pytest.mark.parametrize("name", JOURNEYS)
def test_journeys_edges(runs: dict[str, Run], name: str) -> None:
    run = runs[name]
    table = run.friction.edges
    sums = table.group_by("segment", "segment_value", "src").agg(pl.col("prob").sum())
    assert ((sums["prob"] - 1).abs() < 1e-9).all()
    steps = run.friction.step_metrics.filter(pl.col("segment") == ALL)
    with_next = steps.filter(pl.col("top_next_state").is_not_null())
    assert all(math.isclose(c, 2**h) for c, h in with_next.select("next_step_choices", "next_step_entropy").rows())
    assert (run.friction.funnel_summary is None) == (not run.journey.config.funnels)


def test_eventos_funnel_matches_goal_without_attempt(runs: dict[str, Run]) -> None:
    run = runs["eventos"]
    assert run.friction.funnel_summary is not None
    assert (run.friction.funnel_summary["sessions_completed_without_entry"] == 0).all()
    card = run_explore(run.build, run.journey).eda_data_card
    assert card.filter(pl.col("check") == "goal_without_attempt_pct")["value"].to_list() == [0.0]
