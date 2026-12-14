"""Red de páginas: centralidad, comunidades y pares recíprocos (JA-27)."""

from __future__ import annotations

import os
import subprocess
import sys

import polars as pl
import pytest

from ja.friction.groups import ALL
from ja.friction.network import network, with_reciprocal
from tests.friction.conftest import JOURNEYS, Run


def _edges(rows: list[tuple[str, str, int]]) -> pl.DataFrame:
    return pl.DataFrame(rows, schema=["src", "dst", "transitions"], orient="row")


# A → B (30), A → C (10), B → D, C → D, D → A
DIAMOND = [("A", "B", 30), ("A", "C", 10), ("B", "D", 30), ("C", "D", 10), ("D", "A", 40)]


def test_four_node_graph_by_hand() -> None:
    pages = {r["state"]: r for r in network(_edges(DIAMOND), 10).to_dicts()}
    # PageRank con d = 0.85 y base 0.15/4 = 0.0375: b = 0.0375 + 0.85·¾·a, c = 0.0375 + 0.85·¼·a,
    # d = 0.0375 + 0.85·(b + c), a = 0.0375 + 0.85·d → a = 0.1235625 / 0.385875
    a = 0.1235625 / 0.385875
    assert pages["A"]["pagerank"] == pytest.approx(a, abs=1e-9)
    assert pages["B"]["pagerank"] == pytest.approx(0.0375 + 0.85 * 0.75 * a, abs=1e-9)
    assert pages["C"]["pagerank"] == pytest.approx(0.0375 + 0.85 * 0.25 * a, abs=1e-9)
    assert pages["D"]["pagerank"] == pytest.approx(0.10125 + 0.7225 * a, abs=1e-9)
    # Betweenness ÷ (n−1)(n−2) = 6. A: D→B, D→C, B→C, C→B = 4 · D: B→A, C→A, B→C, C→B = 4 · B y C: medio A→D cada una
    assert pages["A"]["betweenness"] == pages["D"]["betweenness"] == pytest.approx(4 / 6)
    assert pages["B"]["betweenness"] == pages["C"]["betweenness"] == pytest.approx(0.5 / 6)
    assert [pages["D"][c] for c in ("in_strength", "out_strength", "in_degree", "out_degree")] == [40, 40, 2, 1]


def test_small_edges_are_left_out() -> None:
    assert network(_edges(DIAMOND), 30)["state"].to_list() == ["A", "B", "D"]
    assert network(_edges(DIAMOND), 100).is_empty()


TWO_GROUPS = [
    ("M", "N", 50), ("N", "M", 50), ("N", "O", 50), ("O", "M", 50), ("B", "Z", 50), ("Z", "B", 50), ("Z", "C", 50),
    ("C", "B", 50), ("O", "B", 10),
]  # fmt: skip


def test_communities_are_numbered_by_smallest_name_whatever_the_row_order() -> None:
    table = _edges(TWO_GROUPS)
    first = network(table, 10)
    assert dict(first.select("state", "community").rows()) == {"B": 1, "C": 1, "Z": 1, "M": 2, "N": 2, "O": 2}
    for seed in range(5):
        assert network(table.sample(fraction=1, shuffle=True, seed=seed), 10).equals(first)


def test_reciprocal_pairs() -> None:
    table = with_reciprocal(_edges([("A", "B", 30), ("B", "A", 30), ("A", "C", 50), ("C", "A", 29)]), 30)
    reciprocal = {(s, d): r for s, d, r in table.select("src", "dst", "is_reciprocal").rows()}
    assert reciprocal == {("A", "B"): True, ("B", "A"): True, ("A", "C"): False, ("C", "A"): False}


def test_communities_do_not_depend_on_the_hash_seed(
    runs: dict[str, Run], tmp_path_factory: pytest.TempPathFactory
) -> None:
    path = tmp_path_factory.mktemp("net") / "edges.parquet"
    runs["articulos"].friction.edges.filter(pl.col("segment") == ALL).write_parquet(path)
    code = "import sys, polars as pl; from ja.friction.network import network; " \
           "print(network(pl.read_parquet(sys.argv[1]), 30)['community'].to_list())"  # fmt: skip
    outputs = {
        subprocess.run(
            [sys.executable, "-c", code, str(path)],
            env={**os.environ, "PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        for seed in ("1", "2", "3")
    }
    assert len(outputs) == 1


@pytest.mark.parametrize("name", JOURNEYS)
def test_journeys_network(runs: dict[str, Run], name: str) -> None:
    steps = runs[name].friction.step_metrics.filter(pl.col("segment") == ALL)
    assert steps["pagerank"].sum() == pytest.approx(1.0, abs=1e-8)
    assert steps["in_strength"].sum() == steps["out_strength"].sum()
    labels = steps["community"].drop_nulls().unique().sort().to_list()
    assert labels == list(range(1, len(labels) + 1)) and len(labels) >= 2
