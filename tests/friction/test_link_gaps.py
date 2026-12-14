"""Huecos de enlace (JA-28)."""

from __future__ import annotations

import polars as pl
import pytest

from ja.config.models import ThresholdsConfig
from ja.friction.groups import ALL
from ja.friction.link_gaps import link_gaps
from tests.friction.conftest import JOURNEYS, Run
from tests.friction.test_edges_funnels import _paths

LIMITS = ThresholdsConfig(min_page_sessions=3)


def test_detour_and_linked_pairs_by_hand() -> None:
    # A y C siempre juntas y siempre con un desvío; L y M siempre juntas y seguidas; 4 sesiones de otra cosa
    table = link_gaps(_paths("AxC", "AyC", "CzA", "LM", "ML", "LM", "w", "w", "w", "w"), 10, [], LIMITS)
    rows = {(r["a"], r["b"]): r for r in table.to_dicts()}
    ac = rows["A", "C"]
    assert (ac["sessions_a"], ac["sessions_b"], ac["sessions_both"]) == (3, 3, 3)
    assert ac["co_visit_lift"] == pytest.approx((3 / 10) / (3 / 10 * 3 / 10))
    assert (ac["sessions_direct"], ac["direct_share"], ac["detour_sessions"]) == (0, 0.0, 3)
    assert ac["link_reading"] == "possible_missing_link"
    assert (rows["L", "M"]["direct_share"], rows["L", "M"]["link_reading"]) == (1.0, "linked")
    assert rows["A", "x"]["link_reading"] == "linked"


def test_thresholds_and_excluded_pages() -> None:
    runs = _paths("AxC", "AyC", "CzA", "w")
    # con volumen insuficiente, o con un lift exigido más alto, deja de ser un hueco
    for limits in (ThresholdsConfig(min_page_sessions=4), ThresholdsConfig(min_page_sessions=3, link_min_lift=1.5)):
        table = link_gaps(runs, 4, [], limits)
        assert table.filter((pl.col("a") == "A") & (pl.col("b") == "C"))["link_reading"].item() == "weak_association"
    assert "C" not in set(link_gaps(runs, 4, ["C"], LIMITS)["b"])


def test_a_session_with_both_orders_counts_once() -> None:
    table = link_gaps(_paths("ABA"), 1, [], LIMITS)
    assert table.select("a", "b", "sessions_both", "sessions_direct").rows() == [("A", "B", 1, 1)]


@pytest.mark.parametrize("name", JOURNEYS)
def test_journeys_link_gaps(runs: dict[str, Run], name: str) -> None:
    run = runs[name]
    table = run.friction.link_gaps
    assert (table["a"] < table["b"]).all()
    assert (table["sessions_direct"] <= table["sessions_both"]).all()
    pages = {*table["a"], *table["b"]}
    assert not pages & {*run.journey.derived.structural_nodes, "_MISSING"}
    assert table.filter(pl.col("segment") == ALL).height > 0
