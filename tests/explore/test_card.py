"""Data card I (JA-11): umbrales, estados, conteos a mano y verdad plantada."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import polars as pl
import pytest

from ja.explore.card import CARD_COLUMNS, CardRow, card_frame
from ja.explore.checks import complete_weeks, integrity_counts
from ja.explore.source_checks import case_variant_counts
from ja.explore.thresholds import THRESHOLDS, status_for, threshold_for
from tests.explore.conftest import JOURNEYS, Explored

SPEC = Path("docs/spec/03-explore.md")
LIMITS = re.compile(r"^([\d.]+)\s*%?\s*/\s*([\d.]+)\s*%?$")


def spec_thresholds() -> dict[str, tuple[float, float]]:
    """Filas de la tabla de spec 03 §2 con `warn / fail` numérico."""
    text = SPEC.read_text(encoding="utf-8")
    section = text[text.index("## 2.") : text.index("## 3.")]
    out: dict[str, tuple[float, float]] = {}
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 3 or not (match := LIMITS.match(cells[2])):
            continue
        for name in re.findall(r"`([^`]+)`", cells[0]):
            out[name] = (float(match.group(1)), float(match.group(2)))
    return out


def test_thresholds_match_the_spec_table() -> None:
    assert spec_thresholds() == THRESHOLDS


@pytest.mark.parametrize("check", sorted(THRESHOLDS))
def test_status_just_below_and_above_each_threshold(check: str) -> None:
    warn_at, fail_at = THRESHOLDS[check]
    eps = warn_at / 1000
    assert status_for(warn_at - eps, (warn_at, fail_at)) == "ok"
    assert status_for(warn_at, (warn_at, fail_at)) == "warn"
    assert status_for(fail_at - eps, (warn_at, fail_at)) == "warn"
    assert status_for(fail_at, (warn_at, fail_at)) == "fail"
    assert status_for(fail_at + eps, (warn_at, fail_at)) == "fail"


def test_status_without_threshold_or_value_is_info() -> None:
    assert status_for(12.0, None) == "info"
    assert status_for(None, (1.0, 2.0)) == "info"
    assert threshold_for("sessions_without_channel_pct", ("channel",)) == THRESHOLDS["sessions_without_<segmento>_pct"]
    assert threshold_for("sessions_without_channel_pct", ()) is None
    assert threshold_for("null_channel_pct", ("channel",)) is None  # por hit: info desde JA-16b
    assert threshold_for("rows") is None


def test_card_frame_columns_and_status() -> None:
    rows = [CardRow("source", "null_user_pct", 0.5, "pct", "x"), CardRow("size", "rows", 10.0, "rows")]
    card = card_frame(rows, "j", ())
    assert card.columns == CARD_COLUMNS
    assert card["status"].to_list() == ["warn", "info"]
    assert card["warn_at"].to_list() == [0.1, None]


def test_case_variants_by_hand() -> None:
    # "Inicio" ×3 es la canónica; "inicio" ×1 e "INICIO" ×1 son variantes. "Mapa" ×2 y "mapa" ×2: desempate alfabético
    # ("Mapa" < "mapa") → 2 filas de variante. "Solo" no tiene variantes.
    values = ["Inicio"] * 3 + ["inicio", "INICIO"] + ["Mapa", "mapa"] * 2 + ["Solo"]
    assert case_variant_counts(values) == (4, 2)


def test_complete_weeks_by_hand() -> None:
    assert complete_weeks(date(2026, 5, 3), date(2026, 7, 31)) == 12  # domingo → primer lunes 05-04; viernes al final
    assert complete_weeks(date(2026, 5, 4), date(2026, 5, 10)) == 1
    assert complete_weeks(date(2026, 5, 5), date(2026, 5, 10)) == 0


def test_integrity_counts_by_hand() -> None:
    events = pl.DataFrame(
        {
            "user_id": ["a", "a", "a", "b", "c"],
            "session_id": ["1", "1", "1", "1", "2"],
            "hit_id": ["h1", "h2", "h3", "h1", "h5"],
            "state": ["X", "X", "Other", "Other", "Y"],
            "state_raw": ["X", "x", "P1", "P2", "Y"],
            "same_ts_as_prev": [False, True, True, False, False],
            "ts": ["2026-01-01 10:00:00"] * 3 + ["2026-01-01 10:00:00", "2026-01-03 11:00:00"],
        }
    ).with_columns(pl.col("ts").str.to_datetime())
    counts = integrity_counts(events, "Other")
    assert counts["same_second_same_state_rows"] == 1  # X→X sí; X→Other (P1) no
    assert counts["event_id_in_multiple_sessions_rows"] == 1  # h1 en (a,1) y (b,1)
    assert counts["sessions_with_multiple_users"] == 1  # session_id "1" con a y b
    assert counts["session_ids"] == 2 and counts["visits"] == 3 and counts["sessions_over_24h"] == 0


TRUTH_TO_CHECK = {
    "null_user_rows": "null_user_pct",
    "null_session_rows": "null_session_pct",
    "null_timestamp_rows": "null_timestamp_pct",
    "unparseable_timestamp_rows": "unparseable_timestamp_pct",
    "future_timestamp_rows": "future_timestamp_pct",
    "blank_state_rows": "null_or_blank_state_pct",
    "placeholder_state_rows": "placeholder_state_hits_pct",
    "whitespace_state_rows": "state_with_whitespace_pct",
    "case_variant_rows": "states_with_case_variants",
    "negative_dwell_rows": "negative_dwell_pct",
    "dwell_over_1_day_rows": "dwell_over_1_day_pct",
    "identical_duplicate_rows": "identical_duplicate_rows_pct",
    "event_id_in_multiple_sessions_rows": "event_id_in_multiple_sessions_pct",
    "same_second_same_state_rows": "same_second_same_state_rows_pct",
}


@pytest.mark.parametrize("name", JOURNEYS)
def test_planted_quality_counts_reach_the_card(explored: dict[str, Explored], name: str) -> None:
    truth = json.loads(Path(f"harness/synthetic/{name}_truth.json").read_text(encoding="utf-8"))
    item = explored[name]
    counts = item.explore.counts
    card = {row["check"]: row for row in item.explore.eda_data_card.to_dicts()}
    assert counts["rows_read"] == truth["rows"]
    assert counts["sessions_with_multiple_users"] == len(truth["quality"]["sessions_with_multiple_users"])
    assert card["sessions_with_multiple_users_pct"]["note"].startswith("1 of ")
    for key, check in TRUTH_TO_CHECK.items():
        want = truth["quality"][key]
        assert counts[key] == want, key
        note = card[check]["note"]
        assert note.startswith(f"{want} "), (check, note)
        if check.endswith("_pct"):
            total = int(note.split(" of ")[1].split()[0])
            assert card[check]["value"] == round(100 * want / total, 4), check


@pytest.mark.parametrize("name", JOURNEYS)
def test_card_shape_and_window(explored: dict[str, Explored], name: str) -> None:
    item = explored[name]
    card = item.explore.eda_data_card
    assert card.columns == CARD_COLUMNS
    assert set(card["status"]) <= {"ok", "warn", "fail", "info"}
    assert card["check"].n_unique() == card.height
    values = {row["check"]: row["value"] for row in card.to_dicts()}
    assert values["missing_days"] == 1.0 and values["window_days"] == 90.0 and values["complete_weeks"] == 12.0
    assert values["rows"] == item.explore.eda_base.height
    assert values["anomalous_days"] == float(item.explore.eda_daily["is_anomalous"].sum())
    statuses = {row["check"]: row["status"] for row in card.to_dicts()}
    assert statuses["missing_days"] == "warn"
    for segment in item.journey.config.segments.columns:
        assert f"null_{segment}_pct" in values


def test_node_cap_rows(explored: dict[str, Explored]) -> None:
    capped = {r["check"]: r for r in explored["articulos"].explore.eda_data_card.to_dicts()}
    assert capped["nodes_kept_by_cap"]["value"] == 30.0
    for check in ("other_label_hits_pct", "sessions_touching_other_label_pct", "steps_merged_by_cap_pct"):
        assert capped[check]["status"] == "info" and capped[check]["value"] is not None and capped[check]["value"] > 0
    free = {r["check"]: r for r in explored["eventos"].explore.eda_data_card.to_dicts()}
    for check in ("nodes_kept_by_cap", "other_label_hits_pct", "steps_merged_by_cap_pct"):
        assert free[check]["value"] is None and free[check]["note"].startswith("n/a")
