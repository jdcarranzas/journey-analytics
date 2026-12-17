import copy
import json
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from typer.testing import CliRunner

from ja.cli import app
from ja.harness.compare import compare, write_golden
from ja.harness.run import run_pipeline
from tests.builder.helpers import BASE_CONFIG, SCHEMA, hit

runner = CliRunner()


@pytest.fixture
def config_path(tmp_path: Path) -> Path:
    hits: list[dict[str, Any]] = []
    for u in range(6):
        for i, page in enumerate(["A", "B", "A", "C"][: 2 + u % 3]):
            hits.append(hit(f"u{u}", "1", f"2026-07-0{1 + u % 5} 10:00:{i * 10:02d}", page, f"{u}-{i}", pc=i + 1))
    source = tmp_path / "source.parquet"
    pl.DataFrame(hits, schema=SCHEMA).write_parquet(source)
    config = copy.deepcopy(BASE_CONFIG)
    config["source"]["path"] = str(source)
    config["output"] = {"persist": "full"}
    config["run"] = {"now": "2026-07-31"}
    path = tmp_path / "t.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    return path


def tamper(run_dir: Path, table: str, change: pl.Expr) -> None:
    path = run_dir / "tables" / f"{table}.parquet"
    pl.read_parquet(path).with_columns(change).write_parquet(path)


def test_run_writes_tables_and_run_json(config_path: Path, tmp_path: Path) -> None:
    info = run_pipeline(config_path, tmp_path / "out", run_ts=None)
    assert sorted(p.name for p in (tmp_path / "out" / "tables").iterdir()) == [
        "eda_base.parquet",
        "eda_daily.parquet",
        "eda_data_card.parquet",
        "eda_findings.parquet",
        "eda_navigation_drift.parquet",
        "eda_session_profile.parquet",
        "eda_state_stability.parquet",
        "eda_state_weekly.parquet",
        "eda_summary.parquet",
        "eda_user_profile.parquet",
        "edges.parquet",
        "engagement_by_position.parquet",
        "engagement_depth.parquet",
        "events.parquet",
        "events_scored.parquet",
        "friction_pairs.parquet",
        "link_gaps.parquet",
        "loops.parquet",
        "markov_absorption.parquet",
        "markov_path_states.parquet",
        "outcome_summary.parquet",
        "page_value.parquet",
        "runs.parquet",
        "segment_coverage.parquet",
        "session_friction.parquet",
        "session_scores.parquet",
        "sessions.parquet",
        "step_metrics.parquet",
    ]
    saved = json.loads((tmp_path / "out" / "run.json").read_text(encoding="utf-8"))
    assert saved["schema"] == "ja-run/1"
    assert saved["config"]["journey_id"] == "t"
    assert saved["tables"] == info["tables"]
    assert set(saved["timings_secs"]) == {
        "config",
        "builder",
        "explore",
        "friction",
        "paths",
        "write",
        "history",
        "reports",
    }
    assert saved["run_ts"]
    assert sorted(p.name for p in (tmp_path / "out" / "reports").iterdir()) == [
        "explore.html",
        "explore.json",
        "explore_full.html",
        "friction.html",
        "friction.json",
        "friction_full.html",
    ]  # sin metas no hay página de Paths


def test_core_persist_skips_events(config_path: Path, tmp_path: Path) -> None:
    run_pipeline(config_path, tmp_path / "core", [{"output": {"persist": "core"}}])
    for detail in ("events", "eda_base", "eda_daily", "eda_session_profile", "eda_user_profile"):
        assert not (tmp_path / "core" / "tables" / f"{detail}.parquet").exists()
    assert (tmp_path / "core" / "tables" / "eda_data_card.parquet").exists()


def test_identical_runs(config_path: Path, tmp_path: Path) -> None:
    run_pipeline(config_path, tmp_path / "a")
    run_pipeline(config_path, tmp_path / "b")
    identical, report = compare(tmp_path / "a", tmp_path / "b")
    assert identical
    assert report[-1] == "RESULT: ALL IDENTICAL"


def test_content_difference_reports_columns_and_rows(config_path: Path, tmp_path: Path) -> None:
    run_pipeline(config_path, tmp_path / "a")
    run_pipeline(config_path, tmp_path / "b")
    tamper(
        tmp_path / "b",
        "sessions",
        pl.when(pl.col("user_id") == "u1").then(99).otherwise(pl.col("n_hits")).alias("n_hits"),
    )
    identical, report = compare(tmp_path / "a", tmp_path / "b")
    text = "\n".join(report)
    assert not identical
    assert "DIFF sessions" in text
    assert "columnas que difieren: ['n_hits']" in text
    assert "('u1', '1')" in text
    assert report[-1] == "RESULT: 1 TABLE(S) DIFFER"


def test_row_and_schema_differences(config_path: Path, tmp_path: Path) -> None:
    run_pipeline(config_path, tmp_path / "a")
    run_pipeline(config_path, tmp_path / "b")
    runs = tmp_path / "b" / "tables" / "runs.parquet"
    pl.read_parquet(runs).filter(pl.col("user_id") != "u2").write_parquet(runs)
    tamper(tmp_path / "b", "events", pl.col("hit_idx").cast(pl.Int32))
    _, report = compare(tmp_path / "a", tmp_path / "b")
    text = "\n".join(report)
    assert "solo en a: ('u2', '1', 1)" in text
    assert "esquema distinto" in text


def test_float_tolerance(config_path: Path, tmp_path: Path) -> None:
    run_pipeline(config_path, tmp_path / "a")
    run_pipeline(config_path, tmp_path / "b")
    tamper(tmp_path / "b", "sessions", pl.col("total_dwell_secs") + 1e-9)
    assert not compare(tmp_path / "a", tmp_path / "b")[0]
    assert compare(tmp_path / "a", tmp_path / "b", atol=1e-6)[0]


def test_golden_as_side_a(config_path: Path, tmp_path: Path) -> None:
    run_pipeline(config_path, tmp_path / "a")
    golden = write_golden(tmp_path / "a", tmp_path / "golden")
    data = json.loads(golden.read_text(encoding="utf-8"))
    assert data["schema"] == "ja-golden/1"
    assert data["tables"]["sessions"]["rows"] == 6
    assert compare(tmp_path / "golden", tmp_path / "a")[0]
    tamper(tmp_path / "a", "runs", pl.col("state").str.to_lowercase())
    identical, report = compare(tmp_path / "golden", tmp_path / "a")
    assert not identical
    assert "columnas que difieren: ['state']" in "\n".join(report)


def test_cli_run_and_compare_exit_codes(config_path: Path, tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    for target in (a, b):
        result = runner.invoke(
            app, ["run", str(config_path), "--out", str(target), "--now", "2026-07-31", "--window", "7"]
        )
        assert result.exit_code == 0, result.output
    assert json.loads((a / "run.json").read_text(encoding="utf-8"))["window_days"] == 7
    ok = runner.invoke(app, ["compare", str(a), str(b)])
    assert ok.exit_code == 0 and "RESULT: ALL IDENTICAL" in ok.stdout
    tamper(b, "runs", pl.col("hits_in_run") * 2)
    bad = runner.invoke(app, ["compare", str(a), str(b)])
    assert bad.exit_code == 1
    golden = runner.invoke(app, ["golden", str(a), str(tmp_path / "g")])
    assert golden.exit_code == 0
