"""Columnas de etapa por sesión (JA-48): casos calculados a mano."""

from __future__ import annotations

from typing import Any

import polars as pl

from ja.config.models import FrameworkConfig
from ja.framework.stages import COLUMNS, add_stage_columns, stage_columns

FW = FrameworkConfig(
    stages={"S1": ["A"], "S2": ["B"], "S3": ["C"], "S4": ["D"]},
    lateral={"Side": ["L"]},
    states={"Know": ["S1", "S2"], "Trust": ["S3", "S4"]},
    start_state="Unsure",
    next_action_state="Next",
    next_action_nodes=["N"],
    assistant_nodes=["H"],
    min_read_secs=30,
)


def _runs(**sessions: list[tuple[str, float | None]]) -> pl.DataFrame:
    """Una sesión por nombre: [(página, segundos del paso)]."""
    rows = [
        {"journey_id": "j", "user_id": "u", "session_id": sid, "run_idx": i, "state": page, "dwell_run": secs}
        for sid, steps in sessions.items()
        for i, (page, secs) in enumerate(steps, start=1)
    ]
    return pl.DataFrame(rows, schema_overrides={"dwell_run": pl.Float64})


def _by_session(runs: pl.DataFrame) -> dict[str, dict[str, Any]]:
    return {r["session_id"]: {c: r[c] for c in COLUMNS} for r in stage_columns(runs, FW).to_dicts()}


def test_enters_by_a_lateral_group() -> None:
    row = _by_session(_runs(s=[("L", 60), ("X", 10), ("B", 45)]))["s"]
    assert row == {"entry_group": "Side", "entry_stage": "S2", "max_stage": "S2", "stage_gain": 0,
                   "stage_moves_back": 0, "read_pages": 2, "reached_next_action": 0, "next_action_step": None,
                   "consumer_state": "Know", "assist_mode": "content", "journey_type": "Exploratory"}  # fmt: skip


def test_jumps_two_stages() -> None:
    row = _by_session(_runs(s=[("A", 40), ("C", 50)]))["s"]
    assert (row["entry_stage"], row["max_stage"], row["stage_gain"], row["consumer_state"]) == ("S1", "S3", 2, "Trust")


def test_goes_back_and_only_ladder_steps_count() -> None:
    # S3 → S1 baja; el lateral entre medio no cuenta como paso de la escalera; S1 → S2 sube
    row = _by_session(_runs(s=[("C", 5), ("L", 40), ("A", 40), ("B", 10), ("A", 3)]))["s"]
    assert row["stage_moves_back"] == 2
    assert (row["entry_stage"], row["max_stage"], row["stage_gain"]) == ("S3", "S1", -2)
    assert row["read_pages"] == 2  # L y A


def test_starts_at_the_next_action() -> None:
    row = _by_session(_runs(s=[("N", None)]))["s"]
    assert row["reached_next_action"] == 1 and row["next_action_step"] == 1
    assert row["consumer_state"] == "Next" and row["entry_group"] is None and row["assist_mode"] == "none"


def test_without_meaningful_reading() -> None:
    # sin tiempo en la última página no hay lectura, aunque sea larga; 29 s no alcanza
    row = _by_session(_runs(s=[("A", 29), ("H", 100), ("B", None)]))["s"]
    assert (row["max_stage"], row["read_pages"], row["consumer_state"]) == (None, 0, "Unsure")
    assert row["assist_mode"] == "assistant" and row["stage_gain"] is None


def test_hybrid_and_sessions_outside_the_framework() -> None:
    runs = _runs(h=[("A", 30), ("H", 5)], out=[("X", 50), ("Y", 50)])
    assert _by_session(runs)["h"]["assist_mode"] == "hybrid"
    sessions = pl.DataFrame({"journey_id": ["j", "j"], "user_id": ["u", "u"], "session_id": ["out", "h"]})
    joined = add_stage_columns(sessions, runs, FW)
    assert joined["session_id"].to_list() == ["out", "h"]
    assert all(v is None for v in joined.row(0, named=True).values() if v not in ("j", "u", "out"))
