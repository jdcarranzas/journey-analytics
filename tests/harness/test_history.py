"""Historial semanal (JA-52, spec 07 §2): foto por semana lunes–domingo, escrita de forma atómica."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl
import pytest

from ja.config import load_config
from ja.harness import history
from ja.harness.history import HISTORY_COLUMNS, SESSION_TABLES, SNAPSHOT_TABLES, write_history
from ja.harness.run import run_pipeline

EVENTOS = load_config("configs/eventos.json")
WINDOW = (date(2026, 5, 3), date(2026, 7, 31))
TABLES = {"step_metrics": pl.DataFrame({"state": ["A", "B"], "arrivals": [3, 4]}), "sessions": pl.DataFrame({"x": [1]})}


def _rows(out: Path, table: str = "step_metrics") -> list[tuple[date, int]]:
    frame = pl.read_parquet(out / "history" / f"{table}.parquet")
    return list(frame.group_by("as_of_date", maintain_order=True).len().iter_rows())


def test_two_weeks_two_snapshots_same_week_replaces(tmp_path: Path) -> None:
    assert write_history(TABLES, EVENTOS, tmp_path, date(2026, 7, 24), WINDOW) == ["step_metrics"]  # la base no va
    write_history(TABLES, EVENTOS, tmp_path, date(2026, 7, 31), WINDOW)
    assert _rows(tmp_path) == [(date(2026, 7, 24), 2), (date(2026, 7, 31), 2)]
    # el lunes 2026-07-27 es de la misma semana que el viernes 31: reemplaza su foto entera
    write_history({"step_metrics": TABLES["step_metrics"].head(1)}, EVENTOS, tmp_path, date(2026, 7, 27), WINDOW)
    assert _rows(tmp_path) == [(date(2026, 7, 24), 2), (date(2026, 7, 27), 1)]
    frame = pl.read_parquet(tmp_path / "history" / "step_metrics.parquet")
    assert frame.columns[-3:] == list(HISTORY_COLUMNS) and frame["window_days"].unique().to_list() == [90]
    assert frame["window_start"].unique().to_list() == [date(2026, 5, 3)]
    assert sorted(p.name for p in (tmp_path / "history").iterdir()) == ["step_metrics.parquet"]  # sin temporales


@pytest.mark.parametrize("override", [{"run": {"sample_pct": 50}}, {"output": {"history": False}}])
def test_sampled_or_disabled_writes_nothing(tmp_path: Path, override: dict[str, object]) -> None:
    journey = load_config("configs/eventos.json", [override])
    assert write_history(TABLES, journey, tmp_path, date(2026, 7, 31), WINDOW) == []
    assert not (tmp_path / "history").exists()


def test_failed_write_leaves_no_temp_and_keeps_the_old_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_history(TABLES, EVENTOS, tmp_path, date(2026, 7, 24), WINDOW)
    before = (tmp_path / "history" / "step_metrics.parquet").read_bytes()

    def broken(src: str, dst: str) -> None:
        raise OSError("disco lleno")

    monkeypatch.setattr(history.os, "replace", broken)
    with pytest.raises(OSError, match="disco lleno"):
        write_history(TABLES, EVENTOS, tmp_path, date(2026, 7, 31), WINDOW)
    assert [p.name for p in (tmp_path / "history").iterdir()] == ["step_metrics.parquet"]
    assert (tmp_path / "history" / "step_metrics.parquet").read_bytes() == before


def test_run_writes_history_and_leaves_tables_alone(tmp_path: Path) -> None:
    out = tmp_path / "eventos"
    run_pipeline("configs/eventos.json", out, [{"run": {"now": "2026-07-31"}}])
    tables = pl.read_parquet(out / "tables" / "step_metrics.parquet")
    snap = pl.read_parquet(out / "history" / "step_metrics.parquet")
    assert snap.drop(HISTORY_COLUMNS).equals(tables) and snap["as_of_date"].unique().to_list() == [date(2026, 7, 31)]
    names = {p.stem for p in (out / "history").iterdir()}
    assert names == {t for t in (*SNAPSHOT_TABLES, *SESSION_TABLES) if (out / "tables" / f"{t}.parquet").exists()}
    assert not {"sessions", "runs", "node_ranking"} & names  # la base se sobreescribe en tables/
    assert not set(HISTORY_COLUMNS) & set(tables.columns)  # D5: solo en el historial


def _scores(sessions: list[str], score: float) -> dict[str, pl.DataFrame]:
    return {"session_scores": pl.DataFrame({"user_id": ["u"] * len(sessions), "session_id": sessions,
                                            "score": [score] * len(sessions)})}  # fmt: skip


def test_session_merge_rescores_without_duplicates(tmp_path: Path) -> None:
    """JA-53 (D7): las sesiones de la ventana nueva reemplazan su fila; las que quedaron fuera conservan la suya."""
    write_history(_scores(["s1", "s2"], 1.0), EVENTOS, tmp_path, date(2026, 7, 24), WINDOW)
    write_history(_scores(["s2", "s3"], 2.0), EVENTOS, tmp_path, date(2026, 7, 31), WINDOW)
    frame = pl.read_parquet(tmp_path / "history" / "session_scores.parquet")
    rows = {r["session_id"]: (r["score"], r["as_of_date"]) for r in frame.iter_rows(named=True)}
    assert frame.height == 3
    assert rows == {"s1": (1.0, date(2026, 7, 24)), "s2": (2.0, date(2026, 7, 31)), "s3": (2.0, date(2026, 7, 31))}
    write_history(_scores(["s2", "s3"], 2.0), EVENTOS, tmp_path, date(2026, 7, 31), WINDOW)  # re-correr: igual
    assert pl.read_parquet(tmp_path / "history" / "session_scores.parquet").equals(frame)
