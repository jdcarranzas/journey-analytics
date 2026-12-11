"""Volumen diario (JA-10): nivel esperado, z robusto, faltantes y verdad plantada."""

from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from ja.explore.base import build_eda_base, window_days_range
from ja.explore.daily import DAILY_COLUMNS, build_eda_daily, expected_levels, robust_scores
from tests.explore.conftest import JOURNEYS, Explored


def test_expected_level_flat_series() -> None:
    assert expected_levels([10.0] * 21) == [10.0] * 21


def test_expected_level_follows_the_local_level() -> None:
    # Días 0–6 en 10 y 7–14 en 20. Día 7: vecinos 0 (10) y 14 (20) → base 15.
    # Nivel(7) = mediana(v4…v10) = mediana(10,10,10,20,20,20,20) = 20; nivel(0) = 10; nivel(14) = mediana(v11…v14) = 20.
    # Esperado = 15 · 20 / mediana(10, 20) = 15 · 20 / 15 = 20.
    values = [10.0] * 7 + [20.0] * 8
    assert expected_levels(values)[7] == pytest.approx(20.0)


def test_spike_with_mad_zero_is_infinite() -> None:
    values: list[float | None] = [10.0] * 28
    values[14] = 30.0
    expected = expected_levels(values)
    assert expected[14] == 10.0  # vecinos 0, 7, 21 en 10; nivel local 10
    z = robust_scores(values, expected)
    assert z[13] == 0.0 and z[14] == math.inf


def test_robust_z_by_hand() -> None:
    # Residuos 0, 1, -1, 2, 8 → mediana 1, desvíos |r-1| = 1, 0, 2, 1, 7 → MAD 1 → escala 1.4826.
    values = [10.0, 11.0, 9.0, 12.0, 18.0]
    z = robust_scores(values, [10.0] * 5)
    assert z == pytest.approx([0.0, 1 / 1.4826, -1 / 1.4826, 2 / 1.4826, 8 / 1.4826])


def test_missing_day_is_not_a_neighbor_and_has_no_z() -> None:
    # Vecinos del día 0: 7 (faltante) y 14. Si el faltante contara como 0, la base sería mediana(0, 10) = 5.
    values: list[float | None] = [10.0] * 15
    values[7] = None
    expected = expected_levels(values)
    assert expected[0] == 10.0 and expected[14] == 10.0
    assert expected[7] == 10.0  # el faltante tiene esperado (vecinos 0 y 14)
    assert robust_scores(values, expected)[7] is None


def test_short_window_has_no_expected_level() -> None:
    values: list[float | None] = [5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0]
    assert expected_levels(values) == [None] * 7
    assert robust_scores(values, expected_levels(values)) == [None] * 7


def _base(days: dict[date, int]) -> pl.DataFrame:
    rows = [
        {"user_id": f"u{i // 2}", "session_id": f"s{day.isoformat()}-{i // 2}", "date": day}
        for day, hits in days.items()
        for i in range(hits)
    ]
    return pl.DataFrame(rows, schema={"user_id": pl.String, "session_id": pl.String, "date": pl.Date})


def test_daily_table_fills_missing_days() -> None:
    first = date(2026, 1, 5)
    hits = {first + timedelta(days=i): 4 for i in range(10) if i != 3}
    daily = build_eda_daily(_base(hits), first, first + timedelta(days=9), "j")
    assert daily.columns == DAILY_COLUMNS
    assert daily.height == 10
    gap = daily.row(3, named=True)
    assert (gap["hits"], gap["sessions"], gap["users"], gap["is_missing"], gap["is_anomalous"]) == (
        0,
        0,
        0,
        True,
        False,
    )
    assert gap["hits_per_session"] is None and gap["sessions_z"] is None
    day = daily.row(0, named=True)
    assert (day["hits"], day["sessions"], day["users"], day["hits_per_session"]) == (4, 2, 2, 2.0)
    assert daily.filter(~pl.col("is_missing"))["is_anomalous"].sum() == 0


def test_window_range() -> None:
    start, end = datetime(2026, 3, 1, 5), datetime(2026, 7, 31, 23)
    assert window_days_range(start, end, 90) == (date(2026, 5, 3), date(2026, 7, 31))
    assert window_days_range(start, end, None) == (date(2026, 3, 1), date(2026, 7, 31))
    assert window_days_range(start, end, 1000) == (date(2026, 3, 1), date(2026, 7, 31))


def test_eda_base_keeps_visits_that_start_in_the_window() -> None:
    events = pl.DataFrame(
        {
            "user_id": ["a", "a", "b", "c"],
            "session_id": ["1", "1", "2", "3"],
            "ts": [
                datetime(2026, 1, 4, 23, 50),
                datetime(2026, 1, 5, 0, 10),
                datetime(2026, 1, 5, 9),
                datetime(2026, 1, 8, 13),
            ],
        }
    )
    base = build_eda_base(events, date(2026, 1, 5))
    assert base["session_id"].to_list() == ["2", "3"]
    assert base["week"].to_list() == [date(2026, 1, 5), date(2026, 1, 5)]  # lunes
    assert base["hour"].to_list() == [9, 13]
    assert base["date"].to_list() == [date(2026, 1, 5), date(2026, 1, 8)]


@pytest.mark.parametrize("name", JOURNEYS)
def test_planted_missing_and_spike_days(explored: dict[str, Explored], name: str) -> None:
    truth = json.loads(Path(f"harness/synthetic/{name}_truth.json").read_text(encoding="utf-8"))
    effects = {e["id"]: e for e in truth["effects"]}
    daily = explored[name].explore.eda_daily
    by_date = {row["date"].isoformat(): row for row in daily.to_dicts()}
    missing = by_date[effects["missing_day"]["date"]]
    assert missing["is_missing"] and missing["sessions"] == 0
    assert daily["is_missing"].sum() == 1
    spike = by_date[effects["spike_day"]["date"]]
    assert spike["is_anomalous"] and spike["sessions_z"] > 3.5


@pytest.mark.parametrize("name", JOURNEYS)
def test_eda_base_matches_window_and_events(explored: dict[str, Explored], name: str) -> None:
    item = explored[name]
    base, daily = item.explore.eda_base, item.explore.eda_daily
    assert base.columns == [*item.build.events.columns, "date", "week", "hour"]
    assert daily["hits"].sum() == base.height
    window = item.build.window_sessions(item.journey.config.analysis.window_days)
    in_journey = base.join(window.select("user_id", "session_id"), on=["user_id", "session_id"], how="semi")
    assert in_journey.select("user_id", "session_id").n_unique() == window.height
    assert daily.height == item.journey.config.analysis.window_days
