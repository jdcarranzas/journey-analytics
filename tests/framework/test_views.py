"""Vistas del marco por grupo (JA-50): `framework_summary` y `framework_returns`, a mano."""

from __future__ import annotations

from datetime import datetime, timedelta

import polars as pl
import pytest

from ja.config import load_config
from ja.framework.views import framework_returns, framework_summary
from ja.stats import wilson

CONFIG = load_config("configs/guia.json").config  # etapas Entender…Decidir; vuelta = returned__return_30d
T0 = datetime(2026, 7, 1)


def _sessions(*rows: tuple[str, str | None, str | None, int, str, str, int | None]) -> pl.DataFrame:
    """(usuario, tipo, etapa de entrada, llega, estado, modo, vuelve); una visita por día, en orden."""
    keys = ["user_id", "journey_type", "entry_stage", "reached_next_action", "consumer_state", "assist_mode",
            "returned__return_30d"]  # fmt: skip
    frame = pl.DataFrame([dict(zip(keys, r, strict=True)) for r in rows], schema_overrides={"entry_stage": pl.String})
    return frame.with_columns(
        session_id=pl.int_range(pl.len()).cast(pl.String),
        session_start=pl.Series([T0 + timedelta(days=i) for i in range(frame.height)]),
    )


SESSIONS = _sessions(
    ("a", "High-value", "Evaluar", 1, "Acción siguiente", "hybrid", 1),
    ("b", "Quick answer", "Entender", 0, "Comprensión", "content", 0),
    ("b", "Exploratory", "Entender", 1, "Acción siguiente", "content", None),
    ("c", "Unresolved", None, 0, "Incertidumbre", "none", 1),
    ("c", "Unresolved", None, 0, "Incertidumbre", "assistant", 0),
    ("d", None, None, 0, "x", "x", 0),  # fuera del marco: los demás campos no se leen
)


def _view(table: pl.DataFrame, view: str) -> dict[str, tuple[int, int]]:
    rows = table.filter(pl.col("view") == view)
    return {r["category"]: (r["sessions"], r["base_sessions"]) for r in rows.to_dicts()}


def test_summary_by_hand() -> None:
    table = framework_summary(SESSIONS, CONFIG)
    assert _view(table, "in_framework") == {"in_framework": (5, 6)}
    assert _view(table, "journey_type") == {"High-value": (1, 5), "Friction": (0, 5), "Unresolved": (2, 5),
                                            "Exploratory": (1, 5), "Quick answer": (1, 5)}  # fmt: skip
    assert list(_view(table, "consumer_state")) == ["Incertidumbre", "Comprensión", "Confianza", "Acción siguiente"]
    assert _view(table, "next_action_by_entry_stage") == {"Entender": (1, 2), "Aprender": (0, 0), "Evaluar": (1, 1),
                                                          "Decidir": (0, 0)}  # fmt: skip
    assert _view(table, "return_by_assist_mode")["content"] == (0, 1)  # la censurada no cuenta
    row = table.filter((pl.col("view") == "next_action_by_entry_stage") & (pl.col("category") == "Entender")).row(
        0, named=True
    )
    assert row["share"] == 0.5 and row["ci_low"] == pytest.approx(wilson(1, 2)[0]) and row["low_confidence"]
    empty = table.filter(pl.col("base_sessions") == 0)
    assert empty["share"].is_null().all() and empty["ci_low"].is_null().all()


def test_returns_by_hand() -> None:
    # a: una sola visita; b: la primera no llega y después llega (más lejos); c: dos visitas sin avanzar
    row = framework_returns(SESSIONS, CONFIG).row(0, named=True)
    assert (row["users"], row["users_further"], row["share"]) == (2, 1, 0.5)
