"""Verificador independiente de Friction y verdad plantada de Friction (JA-24)."""

from __future__ import annotations

import shutil
from pathlib import Path

import polars as pl
import pytest
from typer.testing import CliRunner

from ja.cli import app
from ja.harness.run import run_pipeline
from ja.harness.verifiers.friction import structural_nodes, verify_friction
from ja.harness.verifiers.truth import friction_effects, verify_truth


@pytest.fixture(scope="module")
def guia(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("friction") / "guia"
    run_pipeline("configs/guia.json", out, [{"run": {"now": "2026-07-31"}}])
    return out


def _tampered(run: Path, tmp_path: Path, state: str, change: pl.Expr) -> Path:
    target = tmp_path / "run"
    shutil.copytree(run, target)
    path = target / "tables" / "step_metrics.parquet"
    frame = pl.read_parquet(path)
    hit = (pl.col("segment") == "ALL") & (pl.col("state") == state)
    assert frame.filter(hit).height == 1
    frame.with_columns(pl.when(hit).then(change).otherwise(pl.col(change.meta.output_name()))).write_parquet(path)
    return target


def test_real_run_has_no_differences(guia: Path) -> None:
    ok, report = verify_friction(guia)
    assert ok and report[-1] == "RESULT: 0 DIFFERENCES"


@pytest.mark.parametrize(
    "change",
    [
        pl.col("friction_score") + 0.001,
        pl.col("arrivals") + 1,
        pl.col("bounce_back_rate") * 0.5,
        pl.col("exit_after_arrival_rate") - 0.01,
        pl.col("forward_rate") + 0.01,
        pl.col("quick_bounce_rate") + 0.01,
        pl.col("base_friction") + 0.01,
        pl.lit("typical").alias("friction_tier"),
    ],
)
def test_detects_each_mutated_cell(guia: Path, tmp_path: Path, change: pl.Expr) -> None:
    ok, report = verify_friction(_tampered(guia, tmp_path, "Glosario", change))
    assert not ok and report[-1] == "RESULT: 1 DIFFERENCES"
    assert any(line.strip().startswith(f"Glosario.{change.meta.output_name()}") for line in report)


def test_cli(guia: Path) -> None:
    result = CliRunner().invoke(app, ["verify", "friction", str(guia)])
    assert result.exit_code == 0 and "RESULT: 0 DIFFERENCES" in result.output


def test_structural_nodes_follow_the_spec() -> None:
    config = {
        "goals": [{"type": "reaches_node", "nodes": ["G"], "attempt_nodes": ["A"], "funnel_nodes": ["F"]},
                  {"type": "return", "nodes": []}],
        "funnels": [{"entry": "E", "complete": "C", "interrupt": None}],
        "other_terminals": {"x": ["T"]},
    }  # fmt: skip
    assert structural_nodes(config) == {"G", "A", "F", "E", "C", "T"}


def test_friction_truth_statuses() -> None:
    effects = {"friction_with_cost": {"page": "P"}, "backtrack_without_cost": {"page": "Q"}}

    def status(p: str, q: str) -> list[str]:
        steps = {"P": {"friction_reading": p}, "Q": {"friction_reading": q}}
        return [e.status for e in friction_effects(effects, steps)]

    assert status("friction", "navigation") == ["recovered", "recovered"]
    assert status("friction_small", "navigation") == ["weak", "recovered"]
    assert status("navigation", "friction") == ["missed", "missed"]
    assert friction_effects({}, {}) == []


def test_real_run_truth_includes_friction(guia: Path) -> None:
    ok, report, _ = verify_truth(guia)
    assert ok and report[-1] == "RESULT: 20/20 recovered · 0 masked · 0 weak · 0 missed"
