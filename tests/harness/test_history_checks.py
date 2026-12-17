"""`--seq`, `check-history` y `check-window` (JA-54): pasan con una secuencia real y detectan cada rotura plantada."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

import polars as pl
import pytest
from typer.testing import CliRunner

from ja.cli import app
from ja.harness.history_checks import check_history, check_window

runner = CliRunner()


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    root = tmp_path_factory.mktemp("seq")
    seq = runner.invoke(app, ["run", "configs/eventos.json", "--out", str(root / "seq"), "--seq", "harness/seq.json"])
    assert seq.exit_code == 0 and "[3/3 · 2026-07-31]" in seq.output, seq.output
    assert (
        runner.invoke(
            app, ["run", "configs/eventos.json", "--out", str(root / "base"), "--now", "2026-07-31"]
        ).exit_code
        == 0
    )
    return root / "base", root / "seq"


def _copy(run: Path, tmp_path: Path) -> Path:
    shutil.copytree(run, tmp_path / "run")
    return tmp_path / "run"


def _edit(path: Path, change: Callable[[pl.DataFrame], pl.DataFrame]) -> None:
    change(pl.read_parquet(path)).write_parquet(path)


def test_real_sequence_is_ok(runs: tuple[Path, Path]) -> None:
    base, seq = runs
    ok, report = check_history(base, seq, weeks=2)
    assert ok and report[-1] == "RESULT: OK", report
    assert check_window(base)[1][-1] == "RESULT: OK"
    weeks = pl.read_parquet(seq / "history" / "step_metrics.parquet")["as_of_date"].unique().sort().to_list()
    assert [str(d) for d in weeks] == ["2026-07-24", "2026-07-31"]  # la tercera corrida reemplazó a la segunda


def _second_photo(frame: pl.DataFrame) -> pl.DataFrame:
    last = frame["as_of_date"].max()
    return pl.concat(
        [frame, frame.filter(pl.col("as_of_date") == last).with_columns(pl.col("as_of_date") - timedelta(1))]
    )


def _repeat_row(frame: pl.DataFrame) -> pl.DataFrame:
    return pl.concat([frame, frame.head(1)])


def _rescore(frame: pl.DataFrame) -> pl.DataFrame:
    return frame.with_columns(pl.col("intent_score") * 2)


BREAKS: dict[str, tuple[str, Callable[[Path], object]]] = {
    "duplicate_photo": ("misma semana", lambda h: _edit(h / "step_metrics.parquet", _second_photo)),
    "repeated_session": ("filas repetidas", lambda h: _edit(h / "session_scores.parquet", _repeat_row)),
    "temp_file": ("archivo sobrante", lambda h: (h / ".step_metrics.parquet.tmp").write_bytes(b"")),
    "stale_rows": ("re-puntuadas", lambda h: _edit(h / "events_scored.parquet", _rescore)),
}


@pytest.mark.parametrize("broken", BREAKS)
def test_each_break_is_detected(runs: tuple[Path, Path], tmp_path: Path, broken: str) -> None:
    base, seq = runs
    expected, damage = BREAKS[broken]
    target = _copy(seq, tmp_path)
    damage(target / "history")
    ok, report = check_history(base, target, weeks=2)
    assert not ok and any(expected in line for line in report), report
    assert runner.invoke(app, ["check-history", str(base), str(target)]).exit_code == 1


def test_window_breaks_are_detected(runs: tuple[Path, Path], tmp_path: Path) -> None:
    base, _ = runs
    target = _copy(base, tmp_path)
    tables = target / "tables"
    old = pl.read_parquet(tables / "sessions.parquet").sort("session_start").row(0, named=True)  # antes de la ventana
    _edit(tables / "session_scores.parquet", lambda f: pl.concat([f, f.head(1).with_columns(
        pl.lit(old["user_id"]).alias("user_id"), pl.lit(old["session_id"]).alias("session_id"))]))  # fmt: skip
    _edit(tables / "outcome_summary.parquet", lambda f: f.with_columns(pl.col("sessions") + 1))
    ok, report = check_window(target)
    assert not ok, report
    assert any("session_scores: 1 sesiones fuera" in line for line in report)
    assert any("outcome_summary ALL sessions" in line for line in report)
    assert runner.invoke(app, ["check-window", str(target)]).exit_code == 1


def test_seq_must_be_a_list_of_objects(tmp_path: Path) -> None:
    bad = tmp_path / "seq.json"
    bad.write_text('{"run": {}}', encoding="utf-8")
    result = runner.invoke(app, ["run", "configs/eventos.json", "--out", str(tmp_path / "o"), "--seq", str(bad)])
    assert result.exit_code == 2 and not (tmp_path / "o").exists()
