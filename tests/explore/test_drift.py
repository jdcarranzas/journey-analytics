"""Deriva de navegación (JA-14)."""

from __future__ import annotations

import json
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from ja.explore.drift import DRIFT_COLUMNS, build_navigation_drift, transitions_and_entries, week_drift
from ja.explore.weekly import complete_week_starts
from ja.stats import rng_for
from tests.explore.conftest import JOURNEYS, Explored


def _visits(week: date, n: int, path: list[str], offset: int) -> list[tuple[str, str, str, datetime]]:
    start = datetime.combine(week, datetime.min.time())
    return [
        (f"u{offset + i}", "1", page, start + timedelta(hours=i % 100, minutes=k))
        for i in range(n)
        for k, page in enumerate(path)
    ]


def _base(rows: list[tuple[str, str, str, datetime]]) -> pl.DataFrame:
    frame = pl.DataFrame(rows, schema=["user_id", "session_id", "state", "ts"], orient="row")
    return frame.with_columns(pl.col("ts").dt.truncate("1w").dt.date().alias("week"))


def test_transitions_collapse_repeats_and_skip_missing() -> None:
    week = date(2026, 5, 4)
    base = _base(_visits(week, 1, ["A", "A", "_MISSING", "B", "A"], 0))
    pairs, entries = transitions_and_entries(base)
    assert pairs.select("src", "dst").rows() == [("A", "B"), ("B", "A")]
    assert entries.rows() == [(week, "A")]


def test_new_link_week_is_the_only_drift_week() -> None:
    # Grafo de 3 páginas: A → B → C y A → C → B. La semana 6 aparece un link nuevo C → A (40 visitas A → C → A):
    # cambian las salidas de C, no las de A ni B.
    weeks = [date(2026, 5, 4) + timedelta(days=7 * k) for k in range(10)]
    rows: list[tuple[str, str, str, datetime]] = []
    for k, week in enumerate(weeks):
        rows += _visits(week, 60 + k, ["A", "B", "C"], 1000 * k)
        rows += _visits(week, 20 + k % 3, ["A", "C", "B"], 1000 * k + 500)
        if k == 6:
            rows += _visits(week, 40, ["A", "C", "A"], 1000 * k + 800)
    base = _base(rows)
    drift = build_navigation_drift(base, weeks, seed=7, journey_id="j")
    assert drift.columns == DRIFT_COLUMNS
    flagged = drift.filter(pl.col("is_drift_week"))
    assert flagged["week"].to_list() == [weeks[6]]
    assert flagged["top_drift_node"].to_list() == ["C"]
    assert drift.filter(pl.col("week") != weeks[6])["flow_z"].max() < 3.5  # pyright: ignore[reportOperatorIssue]


def test_week_drift_noise_is_seeded_and_near_zero_for_the_window_itself() -> None:
    window = {"A": Counter({"B": 300, "C": 100}), "B": Counter({"C": 200})}
    a = week_drift(window, window, rng_for(1, "explore.drift"))
    b = week_drift(window, window, rng_for(1, "explore.drift"))
    assert a == b
    assert a.js_flow == 0.0 and 0 < a.js_noise < 0.01
    assert week_drift(window, window, np.random.default_rng(2)).js_noise != a.js_noise


def test_complete_weeks_only_get_z() -> None:
    weeks = [date(2026, 5, 4) + timedelta(days=7 * k) for k in range(4)]
    rows = [r for k, w in enumerate(weeks) for r in _visits(w, 30 + k, ["A", "B"], 100 * k)]
    rows += _visits(date(2026, 4, 27), 5, ["A", "B"], 9000)
    drift = build_navigation_drift(_base(rows), complete_week_starts(date(2026, 5, 3), date(2026, 5, 31)), 1, "j")
    partial = drift.filter(~pl.col("complete_week"))
    assert partial["week"].to_list() == [date(2026, 4, 27)]
    assert partial["flow_z"].to_list() == [None] and not partial["is_drift_week"].any()


@pytest.mark.parametrize("name", JOURNEYS)
def test_planted_drift_week(explored: dict[str, Explored], name: str) -> None:
    truth = json.loads(Path(f"harness/synthetic/{name}_truth.json").read_text(encoding="utf-8"))
    effect = next(e for e in truth["effects"] if e["id"] == "drift_week")
    drift = explored[name].explore.eda_navigation_drift
    flagged = drift.filter(pl.col("is_drift_week"))
    card = {r["check"]: r for r in explored[name].explore.eda_data_card.to_dicts()}
    assert card["navigation_drift_weeks"]["value"] == float(flagged.height)
    if name == "articulos":
        # El destino ("Artículo 30") queda fuera del tope de 30 nodos: el link nuevo cae en `other_label`, que
        # "Índice" ya recibe, y no se distingue del ruido. Ver el PR de JA-14.
        assert flagged.is_empty()
        return
    assert flagged.select("week", "top_drift_node").rows() == [
        (date.fromisoformat(effect["week_start"]), effect["src"])
    ]
