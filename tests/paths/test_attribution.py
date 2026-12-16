"""Crédito por página (`attribution`, JA-36)."""

from __future__ import annotations

import numpy as np
import polars as pl
import pytest

from ja.friction.groups import ALL
from ja.friction.markov import MarkovCheckError, Terminals, chain_steps
from ja.paths.attribution import Pages, attribution
from ja.paths.chain import RETURN_TERMINALS, Flows, return_steps
from ja.paths.rules import RULE_COLUMNS
from ja.stats import absorption
from tests.friction.test_edges_funnels import _paths
from tests.paths.conftest import JOURNEYS, Run

GOAL = Terminals({"G": "Goal", "T": "Other"}, "Goal")
# Start → A (3/5), B (1/5), C (1/5); A → B (3/4), G (1/4); B → G (2/4) o sale; C sale
PATHS = ("ABG", "ABG", "AG", "BAB", "C")


def _credit(*paths: str, terminals: Terminals = GOAL, not_content: frozenset[str] = frozenset()) -> pl.DataFrame:
    runs = _paths(*paths)
    steps = chain_steps(runs, terminals)
    flows = Flows.from_steps(steps, terminals)
    pages = Pages.of(flows, runs, set(not_content), 1)
    return attribution(flows, flows.checked(steps, "test"), pages, len(paths), steps)


def _removed(paths: tuple[str, ...], page: str) -> float:
    """p(meta | Start) quitando `page` de verdad: lo que iba a ella va a `Exit site` y se vuelve a resolver."""
    states = ["Start", "A", "B", "C"]
    moves = np.zeros((4, 4), dtype=np.int64)
    ends = np.zeros((4, 2), dtype=np.int64)  # Goal, Exit site
    for path in paths:
        here = 0
        for node in path:
            if node == "G":
                ends[here, 0] += 1
                break
            moves[here, states.index(node)] += 1
            here = states.index(node)
        else:
            ends[here, 1] += 1
    gone = states.index(page)
    ends[:, 1] += moves[:, gone]
    moves[:, gone] = 0
    moves[gone], ends[gone] = 0, [0, 1]  # nadie llega; una salida para que la cadena siga bien definida
    return float(absorption(moves, ends, np.ones(4))[0][0, 0])


def test_removal_effect_matches_removing_the_page_for_real() -> None:
    table = {r["state"]: r for r in _credit(*PATHS).to_dicts()}
    p_start = table["A"]["p_goal_from_start"]
    assert p_start == pytest.approx(3 / 5)  # 3 de 5 sesiones llegan a G
    for page in "ABC":
        assert table[page]["removal_effect"] == pytest.approx(1 - _removed(PATHS, page) / p_start)
    assert table["C"]["removal_effect"] == 0.0
    effects = sum(r["removal_effect"] for r in table.values())
    assert table["A"]["removal_share"] == pytest.approx(table["A"]["removal_effect"] / effects)
    # B la visitan 3 de 5 sesiones: el efecto por alcance es el efecto ÷ 3/5
    assert table["B"]["removal_effect_per_reach"] == pytest.approx(table["B"]["removal_effect"] / (3 / 5))
    assert table["A"]["sessions_with_state"] == 4


def test_content_share_skips_structural_pages() -> None:
    table = {r["state"]: r for r in _credit(*PATHS, not_content=frozenset("A")).to_dicts()}
    assert table["A"]["is_content"] is False and table["A"]["content_share"] is None
    assert table["B"]["content_share"] == pytest.approx(1.0)  # C no aporta


def test_no_goal_reached_gives_zero_effects_and_null_shares() -> None:
    table = _credit("AB", "C")
    assert table["removal_effect"].to_list() == [0.0, 0.0, 0.0]
    assert table["removal_share"].null_count() == 3 and table["content_share"].null_count() == 3


def test_return_chain_ends_in_returned_or_exit() -> None:
    # dos sesiones; la primera vuelve. Sin corte en T: la ruta sigue después del terminal
    runs = _paths("ATB", "AC")
    reached = runs.filter(pl.col("session_id") == "s0").select("user_id", "session_id").unique()
    steps = return_steps(runs, reached)
    assert steps["state"].to_list() == ["A", "T", "B", "Returned", "A", "C"]
    flows = Flows.from_steps(steps, RETURN_TERMINALS)
    solution = flows.checked(steps, "test")
    assert solution.probs[0, 0] == pytest.approx(0.5) and solution.steps[0] == pytest.approx(2.5)
    with pytest.raises(MarkovCheckError):
        flows.checked(return_steps(runs, reached.clear()), "test")


@pytest.mark.parametrize("name", JOURNEYS)
def test_journeys_attribution(runs: dict[str, Run], name: str) -> None:
    table = runs[name].paths.attribution
    assert table is not None and table.filter(pl.col("removal_effect") < 0).is_empty()
    shares = table.group_by("goal", "segment", "segment_value").agg(pl.col("removal_share", "content_share").sum())
    assert ((shares["removal_share"] - 1).abs() < 1e-9).all() and ((shares["content_share"] - 1).abs() < 1e-9).all()
    everyone = table.filter(pl.col("segment") == ALL)
    assert set(everyone["goal"]) == set(runs[name].goals)


def test_booster_has_the_highest_credit_per_reach(runs: dict[str, Run]) -> None:
    table = runs["eventos"].paths.attribution
    assert table is not None
    content = table.filter((pl.col("segment") == ALL) & (pl.col("goal") == "registration") & pl.col("is_content"))
    top = content.sort("removal_effect_per_reach", descending=True)["state"][0]
    assert top == "Guía de requisitos"
    assert content.sort("removal_effect", descending=True)["state"][0] == "Detalle"


def test_simple_rules_with_three_sessions_by_hand() -> None:
    # s0: A B A → G · s1: B C → G · s2: A C (no llega) · C no es contenido
    table = {r["state"]: r for r in _credit("ABAG", "BCG", "AC", not_content=frozenset("C")).to_dicts()}
    assert [table[s]["first_touch"] for s in "ABC"] == [0.5, 0.5, 0.0]
    assert [table[s]["last_touch"] for s in "ABC"] == [0.5, 0.0, 0.5]
    assert [table[s]["linear"] for s in "ABC"] == [0.25, 0.5, 0.25]  # s0 reparte ½ y ½ (A se repite)
    assert [table[s]["first_touch_content"] for s in "AB"] == [0.5, 0.5]
    assert [table[s]["last_touch_content"] for s in "AB"] == [0.5, 0.5]  # en s1, sin C, la última es B
    assert [table[s]["linear_content"] for s in "AB"] == [0.25, 0.75]
    assert table["C"]["linear_content"] is None


def test_rules_are_null_when_nobody_reaches_the_goal() -> None:
    table = _credit("AB", "C")
    assert table.select(RULE_COLUMNS).null_count().row(0) == (3,) * 6


@pytest.mark.parametrize("name", JOURNEYS)
def test_each_rule_adds_up_to_one(runs: dict[str, Run], name: str) -> None:
    table = runs[name].paths.attribution
    assert table is not None
    sums = table.group_by("goal", "segment", "segment_value").agg(pl.col(RULE_COLUMNS).sum())
    for rule in RULE_COLUMNS:
        assert ((sums[rule] - 1).abs() < 1e-9).all(), rule


def test_other_and_missing_buckets_are_not_content(runs: dict[str, Run]) -> None:
    """ "Other" y `_MISSING` son cubetas, no páginas que alguien pueda mejorar (JA-40a)."""
    run = runs["articulos"]
    buckets = [run.journey.config.nodes.resolved_other_label(), "_MISSING"]
    credit, value = run.paths.attribution, run.paths.page_value
    assert credit is not None and value is not None
    rows = credit.filter(pl.col("state").is_in(buckets))
    assert set(rows["state"]) == set(buckets)
    assert not rows["is_content"].any() and rows["content_share"].null_count() == rows.height
    assert value.filter(pl.col("state").is_in(buckets))["value_share"].is_null().all()
