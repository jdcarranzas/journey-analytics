"""Verificador independiente del Markov (JA-32)."""

from __future__ import annotations

import shutil
from pathlib import Path

import polars as pl
import pytest
from typer.testing import CliRunner

from ja.cli import app
from ja.harness.run import run_pipeline
from ja.harness.verifiers.markov import absorb, terminal_labels, transitions, verify_markov


@pytest.fixture(scope="module")
def eventos(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("markov") / "eventos"
    run_pipeline("configs/eventos.json", out, [{"run": {"now": "2026-07-31"}}])
    return out


def test_small_graph_by_hand() -> None:
    # la misma cadena que `test_three_page_chain_by_hand`: p_goal(A) = 2/7, p_goal(B) = 3/7, pasos(A) = 15/7
    weights = transitions([list("ABG"), list("ABA"), ["B"], ["C"]], {"G": "Goal"})
    probs, steps = absorb(weights, "A")
    assert (probs["Goal"], probs["Exit site"], steps) == pytest.approx((2 / 7, 5 / 7, 15 / 7))
    assert absorb(weights, "B")[0]["Goal"] == pytest.approx(3 / 7)
    probs, steps = absorb(weights, "Start")
    assert (probs["Goal"], steps) == pytest.approx((1 / 4, 7 / 4))


def test_paths_are_cut_at_the_first_terminal() -> None:
    weights = transitions([list("ATBG")], {"G": "Goal", "T": "Other"})
    assert weights == {"Start": {"A": 1.0}, "A": {"end:Other": 1.0}}


def test_terminal_labels_follow_the_spec() -> None:
    config = {
        "goals": [{"type": "reaches_node", "primary": True, "label": "Goal", "nodes": ["G"]},
                  {"type": "reaches_node", "primary": False, "label": "Minor", "nodes": ["M"]},
                  {"type": "return", "label": "Back"}],
        "other_terminals": {"Other": ["T", "U"]},
    }  # fmt: skip
    assert terminal_labels(config) == {"G": "Goal", "T": "Other", "U": "Other"}


def test_real_run_has_no_differences(eventos: Path) -> None:
    ok, report = verify_markov(eventos)
    assert ok and report[-1] == "RESULT: 0 DIFFERENCES"


@pytest.mark.parametrize("change", [pl.col("prob") + 1e-6, pl.col("expected_steps") * 1.001])
def test_detects_each_mutated_cell(eventos: Path, tmp_path: Path, change: pl.Expr) -> None:
    run = tmp_path / "run"
    shutil.copytree(eventos, run)
    path = run / "tables" / "markov_absorption.parquet"
    hit = (pl.col("segment") == "ALL") & (pl.col("state") == "Detalle") & (pl.col("terminal") == "Registration")
    frame = pl.read_parquet(path)
    assert frame.filter(hit).height == 1
    column = change.meta.output_name()
    frame.with_columns(pl.when(hit).then(change).otherwise(pl.col(column)).alias(column)).write_parquet(path)
    ok, report = verify_markov(run)
    assert not ok and report[-1] == "RESULT: 1 DIFFERENCES"
    assert any(line.strip().startswith(f"Detalle → Registration.{column}") for line in report)
    result = CliRunner().invoke(app, ["verify", "markov", str(run)])
    assert result.exit_code == 1


def test_detects_a_missing_state(eventos: Path, tmp_path: Path) -> None:
    run = tmp_path / "run"
    shutil.copytree(eventos, run)
    path = run / "tables" / "markov_absorption.parquet"
    pl.read_parquet(path).filter(pl.col("state") != "Detalle").write_parquet(path)
    ok, report = verify_markov(run)
    assert not ok and any("faltan" in line and "Detalle" in line for line in report)


def test_cli(eventos: Path) -> None:
    result = CliRunner().invoke(app, ["verify", "markov", str(eventos)])
    assert result.exit_code == 0 and "RESULT: 0 DIFFERENCES" in result.output
