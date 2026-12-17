"""Modelo `ja-report/1`, catálogo y formato de números (JA-41)."""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from ja.reports.catalog import CATALOG, resolve
from ja.reports.fmt import fmt
from ja.reports.model import QUESTIONS, ReportError, load_report, trace

EXAMPLE = Path(__file__).with_name("example.json")
TABLES = {
    "eda_daily": pl.DataFrame(
        {
            "date": [date(2026, 5, 5), date(2026, 5, 3), date(2026, 5, 4)],  # desordenada: `order` manda
            "sessions": [7892, 63, 103],
            "sessions_expected": [90.0, 70.5, 83.25],
            "is_anomalous": [True, False, False],
            "is_missing": [False, False, False],
        }
    )
}


def example() -> dict[str, Any]:
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def test_fmt_by_hand() -> None:
    assert [fmt(v, "pct") for v in (0.033, 0.0021, 0.0, 1.0, 0.12345)] == ["3.3%", "0.21%", "0%", "100.0%", "12.3%"]
    assert fmt(3.3, "percent") == "3.3%" and fmt(0.0487, "percent") == "0.05%"
    assert (fmt(7892, "int"), fmt(1234567.0, "int"), fmt(1234.56, "num"), fmt(4.2666, "steps")) == (
        "7,892",
        "1,234,567",
        "1,234.6",
        "4.27",
    )
    assert fmt((0.029, 0.037), "ci") == "95% CI 2.9–3.7%"
    assert fmt((0.0012, 0.0031), "ci") == "95% CI 0.12–0.31%"
    assert fmt(None, "pct") == "n/a" and fmt((None, 0.1), "ci") == "n/a"


def test_example_validates_and_traces() -> None:
    report = load_report(EXAMPLE.read_text(encoding="utf-8"))
    assert report.header.question == QUESTIONS["explore"]
    assert trace(report, TABLES) == []
    assert load_report(report.to_json()) == report


def test_key_outside_the_catalog_names_the_field() -> None:
    bad = example()
    bad["kpis"][0]["key"] = "explore.nope"
    with pytest.raises(ReportError, match=r"kpis\.0\.key: 'explore\.nope' no está en el catálogo"):
        load_report(bad)


def test_five_kpis_name_the_field() -> None:
    bad = example()
    bad["kpis"] = [bad["kpis"][0]] * 5
    with pytest.raises(ReportError, match=r"kpis: List should have at most 4 items"):
        load_report(bad)


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        (("header", "question"), "Is it fine?", r"header: la pregunta de explore es fija"),
        (("header", "extra"), 1, r"header\.extra: clave desconocida"),
        (("see", 0, "refs", 0, "where"), {"segment": "ALL"}, r"no se filtra por \['segment'\]"),
    ],
)
def test_rules_without_data(path: tuple[Any, ...], value: Any, message: str) -> None:
    bad = example()
    target = bad
    for step in path[:-1]:
        target = target[step]
    target[path[-1]] = value
    with pytest.raises(ReportError, match=message):
        load_report(bad)


def test_summary_has_at_most_three_cards() -> None:
    bad = example()
    bad["blocks"] = bad["blocks"] * 4
    with pytest.raises(ReportError, match=r"máx\. 3 tarjetas; tiene 4"):
        load_report(bad)
    bad["header"]["page"] = "full"
    load_report(bad)


def test_trace_catches_a_changed_or_unbacked_number() -> None:
    changed = example()
    changed["kpis"][0]["value"] = changed["kpis"][0]["refs"][0]["value"] = 2
    assert trace(load_report(changed), TABLES) == [
        "kpis.0.refs.0 (explore.unusual_days): la tabla da 1, el JSON dice 2"
    ]
    unbacked = copy.deepcopy(example())
    unbacked["blocks"][0]["cards"][0]["elements"][0]["data"]["series"][0]["values"][0] = 64
    assert trace(load_report(unbacked), TABLES) == [
        "blocks.0.cards.0.elements.0: el número 64.0 no sale de ninguna de sus refs"
    ]


def test_catalog_is_in_the_spec_and_resolves() -> None:
    spec = next(Path("docs/spec").glob("07-*.md")).read_text(encoding="utf-8")
    for key, m in CATALOG.items():
        documented = (
            "`full.<tabla>`" if key.startswith("full.") else "`prev.<key>`" if key.startswith("prev.") else f"`{key}`"
        )
        assert documented in spec, f"{key} falta en spec 07 §4.4"
        assert m.agg in {"value", "count", "sum", "max", "min", "list"}
    assert (
        resolve(
            "explore.checks",
            {"status": ["warn", "fail"]},
            {"eda_data_card": pl.DataFrame({"check": ["a", "b", "c"], "status": ["ok", "warn", "fail"]})},
        )
        == 2
    )
