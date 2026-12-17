"""Reportes en el harness (JA-47): `ja compare-reports`, golden del JSON y `--skip-reports`."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from ja.cli import app
from ja.harness.compare import compare, write_golden
from ja.harness.reports import compare_reports
from ja.reports import write_reports
from ja.reports.model import load_report
from tests.reports.conftest import Run


@pytest.fixture
def copy(report_runs: dict[str, Run], tmp_path: Path) -> Path:
    target = tmp_path / "b"
    shutil.copytree(report_runs["eventos"].out, target)
    return target


def _edit(run_dir: Path, stage: str, change: Any) -> None:
    path = run_dir / "reports" / f"{stage}.json"
    page = json.loads(path.read_text(encoding="utf-8"))
    change(page)
    path.write_text(json.dumps(page, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def test_identical_runs_and_golden(report_runs: dict[str, Run], copy: Path, tmp_path: Path) -> None:
    a = report_runs["eventos"].out
    assert compare_reports(a, copy)[1][-1] == "RESULT: ALL IDENTICAL"
    golden = tmp_path / "golden"
    write_golden(a, golden)
    stored = json.loads((golden / "golden.json").read_text(encoding="utf-8"))["reports"]
    assert sorted(stored) == ["explore", "friction", "paths"] and "kpis.0" in stored["paths"]["parts"]
    assert compare_reports(golden, copy)[0] and compare(golden, copy)[0]


def test_a_changed_number_is_detected(report_runs: dict[str, Run], copy: Path, tmp_path: Path) -> None:
    def bump(page: dict[str, Any]) -> None:
        page["kpis"][0]["value"] += 1

    _edit(copy, "explore", bump)
    ok, report = compare_reports(report_runs["eventos"].out, copy)
    assert not ok and report[-1] == "RESULT: 1 PAGE(S) DIFFER"
    assert "DIFF report explore: piezas que difieren: ['kpis.0']" in report
    assert any(line.startswith("    kpis.0.value: 7892") for line in report)
    golden = tmp_path / "golden"
    write_golden(report_runs["eventos"].out, golden)
    assert not compare_reports(golden, copy)[0]
    ok, report = compare(golden, copy)
    assert not ok and report[-1] == "RESULT: 1 PAGE(S) DIFFER"
    assert compare(golden, copy, skip_reports=True)[1][-1] == "RESULT: ALL IDENTICAL"


def test_a_changed_sentence_is_detected(report_runs: dict[str, Run], copy: Path) -> None:
    def reword(page: dict[str, Any]) -> None:
        page["see"][0]["text"] = page["see"][0]["text"].replace("go back", "return")

    _edit(copy, "friction", reword)
    ok, report = compare_reports(report_runs["eventos"].out, copy)
    assert not ok and "DIFF report friction: piezas que difieren: ['see.0']" in report
    result = CliRunner().invoke(app, ["compare-reports", str(report_runs["eventos"].out), str(copy)])
    assert result.exit_code == 1 and "RESULT: 1 PAGE(S) DIFFER" in result.output


def test_a_style_only_change_stays_identical(
    report_runs: dict[str, Run], copy: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pages = {p.stem: load_report(p.read_text(encoding="utf-8")) for p in (copy / "reports").glob("*.json")}
    monkeypatch.setattr(
        sys.modules["ja.reports.render"], "CSS", "body{background:#000}"
    )  # `render` es también la función
    write_reports(pages, copy)
    a = report_runs["eventos"].out
    assert (copy / "reports" / "explore.html").read_text(encoding="utf-8") != (
        a / "reports" / "explore.html"
    ).read_text(encoding="utf-8")
    assert compare_reports(a, copy)[1][-1] == "RESULT: ALL IDENTICAL"
