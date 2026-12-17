"""Etiquetas legibles (JA-47a)."""

from __future__ import annotations

import polars as pl

from ja.reports.fmt import plural
from ja.reports.labels import check_label, group_label, segment_name
from tests.reports.conftest import JOURNEYS, Run


def test_group_labels() -> None:
    assert group_label("channel", "Direct") == "Channel: Direct"
    assert group_label("visit_type", "new") == "Visit: new"
    assert group_label("achieved_primary_goal", "0") == "Reached the goal: no"
    assert group_label("achieved_primary_goal", 1) == "Reached the goal: yes"
    assert segment_name("device_type") == "Device type"


def test_check_labels() -> None:
    assert check_label("missing_days") == "Days without data"
    assert check_label("null_channel_pct") == "Missing channel"
    assert check_label("max_weekly_device_share_swing_pts") == "Largest weekly swing in the device mix"
    assert check_label("some_new_check") == "Some new check"


def test_every_check_of_the_runs_has_a_readable_label(report_runs: dict[str, Run]) -> None:
    for name in JOURNEYS:
        for check in pl.read_parquet(report_runs[name].out / "tables" / "eda_data_card.parquet")["check"]:
            assert "_" not in check_label(check), check


def test_plural() -> None:
    assert (plural(1, "day"), plural(2, "day"), plural(0, "page"), plural(1.0, "day")) == (
        "1 day",
        "2 days",
        "0 pages",
        "1 day",
    )


def test_findings_use_singular_and_plural(report_runs: dict[str, Run]) -> None:
    headlines = pl.read_parquet(report_runs["eventos"].out / "tables" / "eda_findings.parquet")["headline"].to_list()
    assert "1 day in the window has no data: 2026-05-12." in headlines
    assert not [h for h in headlines if "(s)" in h]
