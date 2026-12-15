"""Verdad plantada de Explore (JA-16): recupera todo en una corrida real y detecta cada efecto que se pierde."""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import polars as pl
import pytest
from typer.testing import CliRunner

from ja.cli import app
from ja.harness.run import run_pipeline
from ja.harness.verifiers.truth import drift_effect, verify_truth

EFFECT = {"week_start": "2026-06-29", "src": "A", "dst": "B"}


@pytest.fixture(scope="module")
def eventos(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("truth") / "eventos"
    run_pipeline("configs/eventos.json", out, [{"run": {"now": "2026-07-31"}}])
    return out


def _copy(run: Path, tmp_path: Path) -> Path:
    target = tmp_path / "run"
    shutil.copytree(run, target)
    return target


def _tamper(run: Path, table: str, change: pl.Expr) -> None:
    path = run / "tables" / f"{table}.parquet"
    pl.read_parquet(path).with_columns(change).write_parquet(path)


def test_real_run_recovers_everything(eventos: Path) -> None:
    ok, report, effects = verify_truth(eventos)
    assert ok and report[-1] == "RESULT: 23/23 recovered · 0 masked · 0 weak · 0 missed"
    assert {e.effect for e in effects} >= {"missing_day", "spike_day", "drift_week", "quality.null_user_rows",
                                           "friction_with_cost", "backtrack_without_cost", "goal_booster"}  # fmt: skip


@pytest.mark.parametrize(
    ("table", "change", "effect"),
    [
        (
            "eda_daily",
            pl.when(pl.col("date") == date(2026, 5, 12))
            .then(False)
            .otherwise(pl.col("is_missing"))
            .alias("is_missing"),
            "missing_day",
        ),
        (
            "eda_daily",
            pl.when(pl.col("date") == date(2026, 6, 17)).then(1.0).otherwise(pl.col("sessions_z")).alias("sessions_z"),
            "spike_day",
        ),
        ("eda_navigation_drift", pl.lit("Detalle").alias("top_drift_node"), "drift_week"),
        (
            "eda_data_card",
            pl.when(pl.col("check") == "null_user_pct")
            .then(pl.lit("0 of 1 rows read"))
            .otherwise(pl.col("note"))
            .alias("note"),
            "quality.null_user_rows",
        ),
        (
            "step_metrics",
            pl.when(pl.col("state") == "Guía de requisitos").then(0.0).otherwise(pl.col("p_goal")).alias("p_goal"),
            "goal_booster",
        ),
    ],
)
def test_each_lost_effect_is_missed(eventos: Path, tmp_path: Path, table: str, change: pl.Expr, effect: str) -> None:
    run = _copy(eventos, tmp_path)
    _tamper(run, table, change)
    ok, report, effects = verify_truth(run)
    assert not ok
    assert [e.effect for e in effects if e.status == "missed"] == [effect]
    assert report[-1].endswith("1 missed")


def test_drift_to_a_capped_page_is_masked_not_missed() -> None:
    quiet = {"2026-06-29": {"is_drift_week": False, "top_drift_node": "A"}}
    assert drift_effect(EFFECT, quiet, [{"node": "B", "kept": False}]).status == "masked"
    assert drift_effect(EFFECT, quiet, [{"node": "B", "kept": True}]).status == "missed"
    assert drift_effect(EFFECT, quiet, []).status == "missed"
    found = {"2026-06-29": {"is_drift_week": True, "top_drift_node": "A"}}
    assert drift_effect(EFFECT, found, []).status == "recovered"


def test_cli_exit_codes(eventos: Path, tmp_path: Path) -> None:
    runner = CliRunner()
    assert runner.invoke(app, ["verify", "truth", str(eventos)]).exit_code == 0
    run = _copy(eventos, tmp_path)
    _tamper(run, "eda_navigation_drift", pl.lit(False).alias("is_drift_week"))
    result = runner.invoke(app, ["verify", "truth", str(run)])
    assert result.exit_code == 1 and "missed" in result.output
