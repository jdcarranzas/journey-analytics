"""Del JSON al HTML y `ja rebuild-check` (JA-42)."""

from __future__ import annotations

import json
import re
from html import escape
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from ja.cli import app
from ja.reports.fmt import fmt
from ja.reports.model import load_report
from ja.reports.render import DESCRIPTIVE, embedded_report, rebuild_check, render
from ja.reports.style import DARK, ON_SURFACE, PRINT, TEXT_TOKENS, contrast
from tests.reports.test_model import EXAMPLE

ELEMENTS: list[dict[str, Any]] = [
    {
        "type": "bars",
        "data": {"rows": [{"label": "Comparador", "value": 0.4, "display": "40.0%", "tag": "friction", "tone": "bad"}]},
        "refs": [{"key": "explore.unusual_days", "where": {}, "value": 0.4}],
    },
    {
        "type": "pairs",
        "data": {
            "label": "Page",
            "names": ["Credit", "Last page only"],
            "rows": [{"label": "Guía", "displays": ["31.0%", "12.0%"]}],
        },
    },
    {
        "type": "health",
        "data": {
            "status": "warn",
            "headline": "2 checks to review",
            "rows": [{"label": "null_user_pct", "status": "warn", "display": "0.21%"}],
        },
    },
    {
        "type": "table",
        "data": {
            "columns": ["Page", "Sessions"],
            "numeric": [False, True],
            "rows": [["A", "1,200"], ["B", "9"]],
            "low": [False, True],
        },
    },
    {"type": "text", "data": {"text": "Plain <text> & more"}},
]


def _page() -> str:
    return render(load_report(EXAMPLE.read_text(encoding="utf-8")))


def test_page_holds_every_text_and_formatted_value() -> None:
    raw = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    page = _page()
    report = load_report(raw)
    texts = [report.header.question, *report.header.context, report.foot, DESCRIPTIVE, "What we see"]
    texts += [x for k in report.kpis for x in (k.label, k.display, k.sub)]
    texts += [s.text for s in report.see]
    texts += [x for b in report.blocks for c in b.cards for x in (c.title, c.subtitle)]
    series = raw["blocks"][0]["cards"][0]["elements"][0]["data"]["series"]
    texts += [d for s in series for d in s["displays"]] + [fmt(7892, "int")]
    for text in texts:
        assert escape(text, quote=True) in page, text
    assert page.index("<h1>") < page.index('class="kpis"') < page.index("What we see") < page.index('class="card"')


def test_page_is_self_contained_and_charts_are_accessible() -> None:
    page = _page()
    assert not re.search(r"(src|href)=|@import|url\(|<script(?! type=\"application/json\")", page)
    assert "<svg" in page and "<title>Traffic and trend</title>" in page
    assert '<table class="sr-only"><caption>Traffic and trend</caption>' in page and '<td class="n">7,892</td>' in page
    assert page.count('class="mark"') == 1


def test_every_element_type_renders_and_escapes() -> None:
    raw = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    raw["header"]["page"] = "full"
    raw["blocks"][0]["cards"][0]["elements"] += ELEMENTS
    page = render(load_report(raw))
    for needle in (
        'class="tag bad">friction',
        "Last page only",
        'class="warn">2 checks',
        'class="low"',
        "Plain &lt;text&gt; &amp; more",
    ):
        assert needle in page
    assert embedded_report(page) == load_report(raw)


def test_rebuild_check_detects_a_changed_embedded_value(tmp_path: Path) -> None:
    page = _page()
    (tmp_path / "explore.html").write_text(page, encoding="utf-8", newline="\n")
    assert rebuild_check(tmp_path) == [("explore.html", True, "idéntico")]
    runner = CliRunner()
    assert runner.invoke(app, ["rebuild-check", str(tmp_path)]).exit_code == 0
    changed = page.replace('"display":"1"', '"display":"2"', 1)
    assert changed != page
    (tmp_path / "explore.html").write_text(changed, encoding="utf-8", newline="\n")
    assert rebuild_check(tmp_path)[0][1] is False
    result = runner.invoke(app, ["rebuild-check", str(tmp_path)])
    assert result.exit_code == 1 and "RESULT: 1 PAGE(S) DIFFER" in result.output


@pytest.mark.parametrize("tokens", [DARK, PRINT], ids=["dark", "print"])
def test_contrast(tokens: dict[str, str]) -> None:
    for name in TEXT_TOKENS:
        assert contrast(tokens[name], tokens["bg"]) >= 4.5, name
    for name in ON_SURFACE:
        assert contrast(tokens[name], tokens["surface"]) >= 4.5, name
    assert contrast(tokens["accent"], tokens["surface"]) >= 3  # texto grande (cifras de KPI) si algún día va en acento


def test_contrast_by_hand() -> None:
    assert contrast("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert contrast("#777777", "#FFFFFF") == pytest.approx(4.48, abs=0.01)


def test_interval_goes_on_a_second_line() -> None:
    """JA-47a: en una tabla de pares el intervalo va en su propia línea chica, no partido en la columna."""
    from ja.reports.render import _pairs  # pyright: ignore[reportPrivateUsage]

    html = _pairs(
        {"names": ["Removal effect"], "rows": [{"label": "Detalle", "displays": ["10.0% · 95% CI 8.5–11.7%"]}]}
    )
    assert '<td class="n">10.0%<span class="ci">95% CI 8.5–11.7%</span></td>' in html


def test_chart_has_axis_labels_and_legend() -> None:
    from ja.reports.render import _chart  # pyright: ignore[reportPrivateUsage]

    data = {
        "x": ["d1", "d2"],
        "series": [{"name": "Sessions", "values": [10, 250]}, {"name": "Expected", "values": [12, 11]}],
    }
    html = _chart(data, "Traffic")
    assert '<text x="46" y="32" text-anchor="end">250</text>' in html and 'text-anchor="end">0</text>' in html
    assert '<span class="key s0"></span>Sessions<span class="key s1"></span>Expected' in html
