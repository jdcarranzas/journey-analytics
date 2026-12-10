"""Verificador independiente del Builder: caso chico calculado a mano y mutaciones que debe detectar."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from ja.harness.run import run_pipeline
from ja.harness.verifiers import verify_builder
from ja.harness.verifiers.builder import expected_events, expected_tables, group_hits
from ja.harness.verifiers.quality import marked_counts

T0 = datetime(2026, 1, 1, 10, 0, 0)
CONFIG: dict[str, Any] = {
    "segments": {"channel": "channel", "max_values": 1},
    "sessions": {"start_at": ["H"], "node_flags": {"saw_b": ["B"]}},
    "goals": [
        {"name": "g", "type": "reaches_node", "primary": True, "nodes": ["B"], "attempt_nodes": ["H"]},
        {"name": "back", "type": "return", "days": 14, "to": ["H"], "via": {"segment": "channel", "value": "Organic"}},
    ],
}


def hit(user: str, session: str, idx: int, state: str, secs: float, **extra: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "user_id": user, "session_id": session, "hit_id": f"{session}-{idx}", "state_raw": state, "state": state,
        "ts": T0 + timedelta(seconds=secs), "dwell_reported": None, "order_tiebreak": idx, "hit_idx": idx,
        "same_ts_as_prev": False, "channel": None,
    }  # fmt: skip
    row.update(extra)
    return row


def small_events() -> list[dict[str, Any]]:
    day = 86_400
    return [
        # s1: A › H › B › H H (mismo segundo, desordenados en la entrada) › B; empieza en H
        hit("u1", "s1", 1, "A", 0),
        hit("u1", "s1", 2, "H", 10, channel="Direct"),
        hit("u1", "s1", 3, "B", 20),
        hit("u1", "s1", 5, "H", 40),
        hit("u1", "s1", 4, "H", 40),
        hit("u1", "s1", 6, "B", 70, dwell_reported=5.0),
        # s2: 4 días después, vuelve a H por canal orgánico
        hit("u1", "s2", 1, "H", 4 * day, channel="Organic"),
        # s3: nunca toca H (fuera del journey) y fija el fin de los datos
        hit("u2", "s3", 1, "C", 59 * day),
        # s4: 3 días antes del fin → retornos censurados
        hit("u3", "s4", 1, "H", 56 * day),
    ]


def test_small_case_by_hand() -> None:
    runs, sessions = expected_tables(small_events(), CONFIG)
    s1 = [runs[("u1", "s1", i)] for i in range(1, 5)]
    assert [r["state"] for r in s1] == ["H", "B", "H", "B"]
    assert [r["hits_in_run"] for r in s1] == [1, 1, 2, 1]
    assert [r["dwell_run"] for r in s1] == [10.0, 20.0, 30.0, 5.0]
    assert [r["prev_run_state"] for r in s1] == ["Start", "H", "B", "H"]
    assert [r["is_revisit"] for r in s1] == [False, False, True, True]
    assert [r["is_pingpong"] for r in s1] == [False, False, True, True]
    assert [r["is_exit_run"] for r in s1] == [False, False, False, True]
    assert ("u2", "s3") not in sessions

    a = sessions[("u1", "s1")]
    assert (a["start_step"], a["pre_start_node"], a["steps_before_start"]) == (2, "A", 1)
    assert (a["n_steps"], a["n_hits"], a["total_dwell_secs"], a["path_str"]) == (4, 5, 65.0, "H › B › H › B")
    assert (a["outcome__g"], a["outcome__g__step"], a["attempted__g"], a["achieved_primary_goal"]) == (1, 2, 0, 1)
    assert (a["visit_type"], a["returned_7d"], a["returned__back"], a["saw_b"]) == ("unknown", 1, 1, 1)
    assert a["days_to_next_session"] == pytest.approx((4 * 86_400 - 70) / 86_400)

    b, d = sessions[("u1", "s2")], sessions[("u3", "s4")]
    assert (b["visit_type"], b["session_rank"], b["returned_30d"], b["attempted"]) == ("returning", 2, 0, 1)
    assert (d["visit_type"], d["returned_7d"], d["returned_30d"]) == ("new", None, None)
    # max_values = 1: Direct y Organic empatan con 1 sesión → gana Direct (alfabético)
    assert (a["channel"], b["channel"], d["channel"]) == ("Direct", "Other", "unknown")


def test_event_order_and_derivatives() -> None:
    derived = expected_events(group_hits(small_events()))
    assert derived[("u1", "s1", 4)]["hit_id"] == "s1-4"
    assert derived[("u1", "s1", 5)]["same_ts_as_prev"] is True
    assert derived[("u1", "s1", 4)]["secs_to_next"] == 0.0
    assert derived[("u1", "s1", 6)]["secs_to_next"] == 5.0
    assert derived[("u2", "s3", 1)]["secs_to_next"] is None


def test_marked_counts() -> None:
    rows = [
        {"state_raw": " Detalle", "state": "Detalle", "dwell_reported": -1.0, "hit_id": "x", "session_id": "s",
         "user_id": "u", "same_ts_as_prev": False},
        {"state_raw": "Detalle", "state": "Detalle", "dwell_reported": 90_000.0, "hit_id": "x", "session_id": "t",
         "user_id": "u", "same_ts_as_prev": True},
        {"state_raw": "DETALLE", "state": "Detalle", "dwell_reported": None, "hit_id": "y", "session_id": "t",
         "user_id": "v", "same_ts_as_prev": False},
        {"state_raw": "", "state": "_MISSING", "dwell_reported": 1.0, "hit_id": "z", "session_id": "t",
         "user_id": "u", "same_ts_as_prev": False},
    ]  # fmt: skip
    counts = marked_counts(rows)
    assert counts == {
        "blank_state_rows": 1, "missing_state_rows": 1, "whitespace_state_rows": 1, "case_variant_rows": 1,
        "negative_dwell_rows": 1, "dwell_over_1_day_rows": 1, "event_id_in_multiple_sessions_rows": 1,
        "sessions_with_multiple_users": 1, "same_second_rows": 1,
    }  # fmt: skip


@pytest.fixture(scope="module")
def portada_run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("verify") / "portada"
    run_pipeline("configs/portada.json", out, run_ts=datetime(2026, 1, 1))
    return out


def mutate(base: Path, tmp_path: Path, table: str, change: pl.Expr | None = None, drop_first: bool = False) -> Path:
    target = tmp_path / "run"
    shutil.copytree(base, target)
    path = target / "tables" / f"{table}.parquet"
    frame = pl.read_parquet(path)
    if drop_first:
        frame = frame.slice(1)
    if change is not None:
        first = pl.int_range(pl.len()) == 0
        frame = frame.with_columns(pl.when(first).then(change).otherwise(pl.col(change.meta.output_name())))
    frame.write_parquet(path)
    return target


def test_real_run_has_zero_differences(portada_run: Path) -> None:
    ok, report = verify_builder(portada_run)
    assert ok, report
    assert report[-1] == "RESULT: 0 DIFFERENCES"


@pytest.mark.parametrize(
    ("table", "change", "drop_first", "expected"),
    [
        ("runs", ~pl.col("is_pingpong"), False, "runs.is_pingpong: 1 filas difieren"),
        ("runs", pl.col("dwell_run") + 1, False, "runs.dwell_run: 1 filas difieren"),
        ("runs", None, True, "runs: 1 filas faltan y 0 sobran"),
        ("sessions", pl.lit("returning").alias("visit_type"), False, "sessions.visit_type"),
        ("sessions", pl.lit(1, dtype=pl.Int8).alias("returned_7d"), False, "sessions.returned_7d"),
        ("events", pl.lit(999.0).alias("secs_to_next"), False, "events.secs_to_next: 1 filas difieren"),
    ],
)
def test_detects_mutations(
    portada_run: Path, tmp_path: Path, table: str, change: pl.Expr | None, drop_first: bool, expected: str
) -> None:
    ok, report = verify_builder(mutate(portada_run, tmp_path, table, change, drop_first))
    assert not ok
    assert any(line.startswith(expected) for line in report), report


def test_detects_truth_mismatch(portada_run: Path, tmp_path: Path) -> None:
    truth = json.loads(Path("harness/synthetic/portada_truth.json").read_text(encoding="utf-8"))
    truth["quality"]["identical_duplicate_rows"] += 1
    path = tmp_path / "truth.json"
    path.write_text(json.dumps(truth), encoding="utf-8")
    ok, report = verify_builder(portada_run, path)
    assert not ok
    assert any(line.startswith("source.duplicate_rows_removed") for line in report), report


def test_cli_exit_codes(portada_run: Path, tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from ja.cli import app

    runner = CliRunner()
    good = runner.invoke(app, ["verify", "builder", str(portada_run)])
    assert good.exit_code == 0
    assert "RESULT: 0 DIFFERENCES" in good.output
    bad = runner.invoke(app, ["verify", "builder", str(mutate(portada_run, tmp_path, "runs", drop_first=True))])
    assert bad.exit_code == 1
