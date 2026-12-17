"""Verificador independiente del marco y su verdad plantada (JA-50)."""

from __future__ import annotations

import shutil
from pathlib import Path

import polars as pl
import pytest
from typer.testing import CliRunner

from ja.cli import app
from ja.harness.run import run_pipeline
from ja.harness.verifiers.framework import expected_session, verify_framework
from ja.harness.verifiers.truth import verify_truth

FW = {
    "stages": {"S1": ["A"], "S2": ["B"]}, "lateral": {"Side": ["L"]}, "states": {"Know": ["S1", "S2"]},
    "start_state": "Unsure", "next_action_state": "Next", "next_action_nodes": ["N"], "assistant_nodes": ["H"],
    "min_read_secs": 30, "explore_min_pages": 2, "friction_min_backtracks": 2, "quick_answer": True,
}  # fmt: skip
CHANGES = [
    ("sessions", "journey_type", pl.col("journey_type").replace({"Unresolved": "Exploratory"})),
    ("sessions", "stage_moves_back", pl.col("stage_moves_back") + 1),
    ("framework_summary", "share", pl.col("share") + 1e-6),
    ("framework_returns", "users_further", pl.col("users_further") + 1),
]


@pytest.fixture(scope="module")
def guia(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("framework") / "guia"
    run_pipeline("configs/guia.json", out)
    return out


def _copy(run: Path, tmp_path: Path) -> Path:
    shutil.copytree(run, tmp_path / "run")
    return tmp_path / "run"


def test_session_by_hand() -> None:
    row = expected_session([(1, "L", 40.0), (2, "B", 5.0), (3, "A", 31.0), (4, "N", None)], FW)
    assert row is not None
    assert (row["entry_group"], row["entry_stage"], row["max_stage"], row["stage_gain"]) == ("Side", "S2", "S1", -1)
    assert (row["stage_moves_back"], row["read_pages"], row["next_action_step"]) == (1, 2, 4)
    assert (row["consumer_state"], row["assist_mode"], row["journey_type"]) == ("Next", "content", "High-value")
    assert expected_session([(1, "X", 50.0)], FW) is None


def test_real_run_has_no_differences_and_recovers_the_framework(guia: Path) -> None:
    ok, report = verify_framework(guia)
    assert ok and report[-1] == "RESULT: 0 DIFFERENCES"
    ok, report, effects = verify_truth(guia)
    assert ok and report[-1] == "RESULT: 23/23 recovered · 0 masked · 0 weak · 0 missed"
    assert {e.effect: e.status for e in effects if e.effect.startswith("framework")} == {
        "framework_entry": "recovered", "framework_hybrid": "recovered"}  # fmt: skip


@pytest.mark.parametrize(("table", "column", "change"), CHANGES, ids=[f"{t}.{c}" for t, c, _ in CHANGES])
def test_each_change_is_detected(guia: Path, tmp_path: Path, table: str, column: str, change: pl.Expr) -> None:
    run = _copy(guia, tmp_path)
    path = run / "tables" / f"{table}.parquet"
    pl.read_parquet(path).with_columns(change.alias(column)).write_parquet(path)
    ok, report = verify_framework(run)
    assert not ok and any(line.startswith(f"  {table}.{column}") for line in report), report


def test_lost_effect_is_missed_and_cli_exit_codes(guia: Path, tmp_path: Path) -> None:
    run = _copy(guia, tmp_path)
    path = run / "tables" / "framework_summary.parquet"
    hybrid = (pl.col("view") == "next_action_by_assist_mode") & (pl.col("category") == "hybrid")
    frame = pl.read_parquet(path)
    zeroed = [pl.when(hybrid).then(0.0).otherwise(pl.col(c)).alias(c) for c in ("share", "ci_low", "ci_high")]
    frame.with_columns(*zeroed).write_parquet(path)
    _, _, effects = verify_truth(run)
    assert {e.effect: e.status for e in effects}["framework_hybrid"] == "missed"
    assert CliRunner().invoke(app, ["verify", "framework", str(guia)]).exit_code == 0
    assert CliRunner().invoke(app, ["verify", "framework", str(run)]).exit_code == 1
