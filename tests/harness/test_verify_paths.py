"""Verificador independiente de Paths y verdad plantada de Paths (JA-40)."""

from __future__ import annotations

import shutil
from pathlib import Path

import polars as pl
import pytest
from typer.testing import CliRunner

from ja.cli import app
from ja.harness.run import run_pipeline
from ja.harness.verifiers.paths import FUNNEL_ONLY, expected_removal, route_key, verify_paths
from ja.harness.verifiers.truth import verify_truth

GROUPING = {"map": {"X": "T", "Y": "T"}, "max_steps": 3}
PATH_CHANGES = [
    ("path_summary", "sessions", pl.col("sessions") + 1),
    ("path_summary", "goal_rate", pl.col("goal_rate") + 1e-6),
    ("path_summary", "efficiency_tier", pl.lit("better")),
    ("attribution", "removal_effect", pl.col("removal_effect") * 1.001),
]


@pytest.fixture(scope="module")
def eventos(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("paths") / "eventos"
    run_pipeline("configs/eventos.json", out, [{"run": {"now": "2026-07-31"}}])
    return out


def _copy(run: Path, tmp_path: Path) -> Path:
    target = tmp_path / "run"
    shutil.copytree(run, target)
    return target


def _tamper(run: Path, table: str, where: pl.Expr, column: str, change: pl.Expr) -> None:
    path = run / "tables" / f"{table}.parquet"
    frame = pl.read_parquet(path)
    assert frame.filter(where).height == 1
    frame.with_columns(pl.when(where).then(change).otherwise(pl.col(column)).alias(column)).write_parquet(path)


def test_route_key_by_hand() -> None:
    assert route_key(list("AXYBG"), {"G"}, set(), GROUPING) == ("A › T › B", 3)
    assert route_key(list("ABCD"), set(), set(), GROUPING) == ("A › B › C › …", 4)
    assert route_key(list("WAWG"), {"G"}, {"W", "G"}, GROUPING) == ("A", 1)
    assert route_key(list("WG"), {"G"}, {"W", "G"}, GROUPING) == (FUNNEL_ONLY, 0)


def test_removal_by_hand() -> None:
    # el grafo de JA-36: p(meta) = 3/5; sin A solo llega B desde Start (1/5 · 1/2 = 1/10)
    config = {"goals": [{"type": "reaches_node", "primary": True, "label": "Goal", "nodes": ["G"], "name": "g"}]}
    effects = expected_removal([list(p) for p in ("ABG", "ABG", "AG", "BAB", "C")], config)
    assert effects["A"] == pytest.approx(1 - (1 / 10) / (3 / 5))
    assert effects["C"] == 0.0


def test_real_run_has_no_differences(eventos: Path) -> None:
    ok, report = verify_paths(eventos)
    assert ok and report[-1] == "RESULT: 0 DIFFERENCES"


@pytest.mark.parametrize(("table", "column", "change"), PATH_CHANGES)
def test_detects_each_mutated_cell(eventos: Path, tmp_path: Path, table: str, column: str, change: pl.Expr) -> None:
    run = _copy(eventos, tmp_path)
    key = "path_key" if table == "path_summary" else "state"
    page = "Buscador › Resultados" if table == "path_summary" else "Detalle"
    where = (pl.col("segment") == "ALL") & (pl.col("goal") == "registration") & (pl.col(key) == page)
    _tamper(run, table, where, column, change)
    ok, report = verify_paths(run)
    assert not ok and report[-1] == "RESULT: 1 DIFFERENCES"
    assert any(page in line and column in line for line in report)
    assert CliRunner().invoke(app, ["verify", "paths", str(run)]).exit_code == 1


def test_detects_a_missing_route(eventos: Path, tmp_path: Path) -> None:
    run = _copy(eventos, tmp_path)
    path = run / "tables" / "path_summary.parquet"
    pl.read_parquet(path).filter(pl.col("path_key") != "Detalle").write_parquet(path)
    ok, report = verify_paths(run)
    assert not ok and any("faltan" in line and "Detalle" in line for line in report)


def test_planted_paths_effects(eventos: Path, tmp_path: Path) -> None:
    ok, _, effects = verify_truth(eventos)
    found = {e.effect: e.status for e in effects}
    assert ok and found["worse_route"] == found["goal_booster_credit"] == "recovered"
    run = _copy(eventos, tmp_path)
    route = (pl.col("segment") == "ALL") & (pl.col("goal") == "registration")
    _tamper(run, "path_summary", route & (pl.col("path_key") == "Buscador › Resultados"), "efficiency_tier",
            pl.lit("similar"))  # fmt: skip
    _tamper(run, "attribution", route & (pl.col("state") == "Detalle"), "removal_effect_per_reach", pl.lit(9.0))
    ok, _, effects = verify_truth(run)
    assert not ok and sorted(e.effect for e in effects if e.status == "missed") == [
        "goal_booster_credit",
        "worse_route",
    ]
