"""Qué miran, quién visita y estabilidad de páginas (JA-13)."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import polars as pl
import pytest

from ja.explore.stability import build_state_stability, series_stats, stability_rows
from ja.explore.weekly import build_state_weekly, complete_week_starts, segment_rows
from tests.explore.conftest import JOURNEYS, Explored


@pytest.mark.parametrize(
    ("series", "flags"),
    [
        ([10, 10, 10, 10], ()),
        ([0, 10, 10, 10], ("late_start",)),
        ([10, 10, 10, 0], ("early_end",)),
        ([10, 0, 10, 10], ("gaps", "volatile")),  # el hueco también sube el CV
        ([10, 4, 16, 10], ("volatile",)),  # CV = 4.899 / 10 = 0.49
        ([10, 9, 11, 10], ()),  # CV = 0.816 / 10
        ([4, 4, 10, 10], ("volatile", "level_shift")),  # 10 / 4 = 2.5; CV = 3.46 / 7 = 0.49
        ([10] * 6 + [21] * 6, ("level_shift",)),  # 21 / 10 = 2.1 con CV = 5.74 / 15.5 = 0.37
        ([21] * 6 + [10] * 6, ("level_shift",)),  # 10 / 21 = 0.48
    ],
)
def test_each_flag_by_hand(series: list[int], flags: tuple[str, ...]) -> None:
    assert series_stats(series).flags == flags


def test_series_stats_values_by_hand() -> None:
    s = series_stats([0, 6, 0, 6, 12])
    assert (s.first, s.last, s.active, s.zero_weeks) == (1, 4, 3, 1)
    assert s.cv == pytest.approx(24**0.5 / 6)  # span [6, 0, 6, 12]: varianza muestral 72 / 3
    assert s.ratio == pytest.approx(9 / 3)  # mitades [0, 6] y [6, 12]; la del medio no cuenta
    assert series_stats([0, 0, 5, 5]).ratio is None  # primera mitad en 0
    assert series_stats([0, 0, 0]).first is None


def _base(rows: list[tuple[str, str, str, str]]) -> pl.DataFrame:
    frame = pl.DataFrame(rows, schema=["user_id", "session_id", "state", "ts"], orient="row")
    return frame.with_columns(pl.col("ts").str.to_datetime()).with_columns(
        pl.col("ts").dt.date().alias("date"), pl.col("ts").dt.truncate("1w").dt.date().alias("week")
    )


def test_state_weekly_and_stability_by_hand() -> None:
    # Ventana sábado 05-02 → domingo 05-17: semana parcial 04-27 y dos completas (05-04 y 05-11).
    base = _base(
        [
            ("a", "1", "X", "2026-05-02 10:00:00"),
            ("a", "2", "X", "2026-05-04 10:00:00"),
            ("a", "2", "Y", "2026-05-04 10:01:00"),
            ("a", "2", "X", "2026-05-04 10:02:00"),
            ("b", "1", "X", "2026-05-12 09:00:00"),
            ("b", "1", "_MISSING", "2026-05-12 09:01:00"),
            ("c", "1", "Y", "2026-05-13 09:00:00"),
        ]
    )
    weekly = build_state_weekly(base, date(2026, 5, 2), date(2026, 5, 17), "j")
    rows = {(r["week"].isoformat(), r["state"]): r for r in weekly.to_dicts()}
    assert set(rows) == {("2026-04-27", "X"), ("2026-05-04", "X"), ("2026-05-04", "Y"), ("2026-05-11", "X"),
                         ("2026-05-11", "Y")}  # fmt: skip
    assert rows[("2026-05-04", "X")]["sessions"] == 1  # una visita con dos hits en X
    assert rows[("2026-05-11", "Y")]["week_sessions"] == 2 and rows[("2026-05-11", "Y")]["share"] == 0.5
    assert not rows[("2026-04-27", "X")]["complete_week"] and rows[("2026-05-11", "X")]["complete_week"]
    stability = {r["state"]: r for r in build_state_stability(base, weekly, "j").to_dicts()}
    assert set(stability) == {"X", "Y"}
    assert stability["X"]["overall_session_share"] == 3 / 4 and stability["X"]["overall_hit_share"] == 4 / 7
    assert stability["Y"]["complete_weeks_active"] == 2 and stability["Y"]["first_seen"] == date(2026, 5, 4)


def test_complete_week_starts_by_hand() -> None:
    assert complete_week_starts(date(2026, 5, 3), date(2026, 5, 17)) == [date(2026, 5, 4), date(2026, 5, 11)]
    assert complete_week_starts(date(2026, 5, 5), date(2026, 5, 10)) == []


def test_card_counts_skip_low_volume() -> None:
    stability = pl.DataFrame(
        {"state": ["A", "B", "C", "D"], "flags": ["late_start", "gaps,volatile", "gaps,low_volume", ""]}
    )
    late, unstable = stability_rows(stability)
    assert (late.value, late.note) == (1.0, "A")
    assert (unstable.value, unstable.note) == (1.0, "B")


def test_segment_swing_and_multiple_values_by_hand() -> None:
    weeks = [date(2026, 5, 4), date(2026, 5, 11)]
    sessions = pl.DataFrame(
        {
            "user_id": ["a", "a", "b", "c", "d", "e"],
            "session_start": [datetime(2026, 5, 4), datetime(2026, 5, 5), datetime(2026, 5, 6),
                              datetime(2026, 5, 11), datetime(2026, 5, 12), datetime(2026, 5, 25)],
            "channel": ["web", "mail", "web", "web", "unknown", "mail"],
        }
    )  # fmt: skip
    swing, without, multi = segment_rows(sessions, ["channel"], weeks)
    # semana 1: web 2/3, mail 1/3; semana 2: web 1/2, unknown 1/2, mail 0 → mayor cambio: unknown 0 → 50 pts
    assert swing.value == 50.0
    # una de 6 sesiones sin canal en ningún hit (`unknown`, spec 01 §5.6): chequeo por sesión, con umbral (JA-16b)
    assert (without.check, without.section, without.value) == ("sessions_without_channel_pct", "quality", 16.6667)
    assert without.note.startswith("1 of 6 window sessions")
    # "unknown" cuenta como valor: d tiene uno solo; a tiene web y mail
    assert (multi.value, multi.note) == (20.0, "1 of 5 window users")


@pytest.mark.parametrize("name", JOURNEYS)
def test_drift_destination_is_not_a_new_page(explored: dict[str, Explored], name: str) -> None:
    truth = json.loads(Path(f"harness/synthetic/{name}_truth.json").read_text(encoding="utf-8"))
    drift = next(e for e in truth["effects"] if e["id"] == "drift_week")
    item = explored[name]
    stability = {r["state"]: r for r in item.explore.eda_state_stability.to_dicts()}
    # En articulos el destino ("Artículo 30") queda fuera del tope de 30 nodos y cae en `other_label`.
    dst = drift["dst"] if drift["dst"] in stability else item.journey.config.nodes.resolved_other_label()
    flags = stability[dst]["flags"].split(",")
    assert "late_start" not in flags and "early_end" not in flags
    # Semanas completas, como la estabilidad: la primera de la ventana es parcial (un solo día).
    weekly = item.explore.eda_state_weekly.filter(pl.col("complete_week"))
    assert weekly.filter(pl.col("state") == dst)["week"].min() == weekly["week"].min()
    card = {r["check"]: r for r in item.explore.eda_data_card.to_dicts()}
    assert card["states_appearing_late_or_ending_early"]["value"] == 0.0
    for segment in item.journey.config.segments.columns:
        assert card[f"max_weekly_{segment}_share_swing_pts"]["status"] == "info"
    assert card["states_for_80pct_sessions"]["value"] is not None
