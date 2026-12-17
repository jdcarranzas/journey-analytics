"""Páginas resumidas de los 4 journeys (JA-43 a JA-45): validan, se reconstruyen y cada número se rastrea a su tabla."""

from __future__ import annotations

import re

import pytest

from ja.reports.full import FULL_TABLES
from ja.reports.model import QUESTIONS, Report, load_report, trace
from ja.reports.render import embedded_report, rebuild_check, render
from tests.explore.test_findings import CAUSAL
from tests.reports.conftest import JOURNEYS, Run

STAGES = ("explore", "friction", "paths")
CASES = [(n, s) for s in STAGES for n in JOURNEYS] + [("guia", "framework")]  # el marco, solo en guia


def page(run: Run, stage: str) -> Report:
    return load_report((run.out / "reports" / f"{stage}.json").read_text(encoding="utf-8"))


def texts(report: Report) -> list[str]:
    out = [*report.header.context, report.foot]
    out += [x for k in report.kpis for x in (k.label, k.sub)] + [s.text for s in report.see]
    for block in report.blocks:
        for card in block.cards:
            out += [card.title, card.subtitle]
            out += [e.data["text"] for e in card.elements if "text" in e.data]
            out += [e.data["headline"] for e in card.elements if "headline" in e.data]
    return out


@pytest.mark.parametrize(("name", "stage"), CASES)
def test_page_validates_rebuilds_and_traces(report_runs: dict[str, Run], name: str, stage: str) -> None:
    run = report_runs[name]
    report = page(run, stage)
    assert report.header.question == QUESTIONS[stage] and report.header.updated == "2026-07-31"
    assert len(report.kpis) <= 4 and len(report.see) <= 4
    assert trace(report, run.tables) == []
    assert all(ok for _, ok, _ in rebuild_check(run.out / "reports"))


RAW = re.compile(r"\b[a-z0-9]+_[a-z0-9_]+\b|\(s\)")  # nombre de columna o de chequeo, plural "(s)"


@pytest.mark.parametrize(("name", "stage"), CASES)
def test_no_raw_labels_on_screen(report_runs: dict[str, Run], name: str, stage: str) -> None:
    """JA-47a: lo que se ve en la página (sin el JSON embebido) no trae ids de columna ni de chequeo."""
    html = (report_runs[name].out / "reports" / f"{stage}.html").read_text(encoding="utf-8")
    visible = re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b.*?</\1>", "", html, flags=re.S))
    assert RAW.findall(visible) == []
    report = page(report_runs[name], stage)
    health = [
        r for b in report.blocks for c in b.cards for e in c.elements if e.type == "health" for r in e.data["rows"]
    ]
    assert [r["display"] for r in health if r["display"].endswith(".0")] == []  # conteos como enteros


@pytest.mark.parametrize(("name", "stage"), CASES)
def test_no_causal_language(report_runs: dict[str, Run], name: str, stage: str) -> None:
    for text in texts(page(report_runs[name], stage)):
        assert [w for w in CAUSAL if re.search(rf"\b{w}\b", text.lower())] == [], text


def test_explore_page_by_journey(report_runs: dict[str, Run]) -> None:
    eventos = page(report_runs["eventos"], "explore")
    assert eventos.header.context[1] == "7,892 sessions from 5,621 users"
    assert eventos.header.context[3] == "Success: Registration (reaching Confirmación)"
    assert [k.display for k in eventos.kpis] == ["7,892", "10", "10"]
    health = eventos.blocks[1].cards[0].elements[0].data
    assert (health["status"], health["headline"]) == ("fail", "10 checks to review (1 at fail level)")
    chart = eventos.blocks[0].cards[0].elements[0].data
    assert len(chart["x"]) == 90 and sorted(chart["marks"]) == ["2026-05-12", "2026-06-17"]
    assert all(not s.text.startswith("Data check") for s in eventos.see)  # calidad va en la tarjeta 2
    portada = page(report_runs["portada"], "explore")
    assert portada.header.context[3] == "Success: no goal page; read as how deep people go"


def test_friction_page_by_journey(report_runs: dict[str, Run]) -> None:
    eventos = page(report_runs["eventos"], "friction")
    assert (eventos.kpis[0].label, eventos.kpis[0].display) == ("Reach Registration", "4.5%")
    assert eventos.kpis[0].sub.startswith("95% CI 4.1–5.0%; by segment from")
    stuck = {r["label"]: r["tag"] for r in eventos.blocks[1].cards[0].elements[0].data["rows"]}
    assert stuck["Comparador"] == "Possible friction" and stuck["Galería"] == "Exploring"  # verdad plantada
    assert eventos.see[0].text.startswith("Comparador: 61.3% of arrivals go back")
    portada = page(report_runs["portada"], "friction")
    assert portada.kpis[0].label == "Go past the first page"
    assert portada.blocks[1].cards[1].subtitle == "Where people go next from Portada"


def test_paths_page_by_journey(report_runs: dict[str, Run]) -> None:
    eventos = page(report_runs["eventos"], "paths")
    assert eventos.kpis[0].display == "4 of 5"
    routes = {r["label"]: r["tag"] for r in eventos.blocks[0].cards[0].elements[0].data["rows"]}
    assert routes["Buscador › Resultados"] == "worse"  # ruta plantada
    pages = eventos.blocks[1].cards[0].elements[0].data["rows"]
    assert pages[0]["label"] == "Guía de requisitos"  # mayor crédito por alcance (verdad plantada)
    second = eventos.blocks[1].cards[1].elements[0].data["rows"]
    assert [r["label"] for r in second] == ["All sessions", "Reached the goal: no", "Visit: new",
                                            "Visit: returning"]  # fmt: skip
    portada = page(report_runs["portada"], "paths")
    assert portada.header.context[-1] == "Routes and pages measured against: Comes back within 30 days"  # D9
    assert "come back within 30 days" in portada.see[0].text


def test_framework_page(report_runs: dict[str, Run]) -> None:
    """JA-51: solo en journeys con marco; KPI de llegada, 3 tarjetas y los efectos plantados a la vista."""
    assert not (report_runs["eventos"].out / "reports" / "framework.json").exists()
    guia = page(report_runs["guia"], "framework")
    assert [k.label for k in guia.kpis] == ["Reach the next action", "Visits that touch the topic",
                                            "Come back and get further"]  # fmt: skip
    assert [c.title for b in guia.blocks for c in b.cards] == ["Next action by entry stage", "Where visits end up",
                                                               "Content and the assistant"]  # fmt: skip
    see = " ".join(s.text for s in guia.see)
    assert "Starting at Evaluate" in see and "Content and assistant" in see  # verdad plantada (generador v5)
    notes = [e.data["text"] for e in guia.blocks[0].cards[0].elements if e.type == "note"]
    assert any("not necessarily bad" in n for n in notes)  # cuidados de lectura (spec 06 §5)


MAX_FULL_BYTES = 2_000_000


@pytest.mark.parametrize(("name", "stage"), CASES)
def test_full_report(report_runs: dict[str, Run], name: str, stage: str) -> None:
    run = report_runs[name]
    path = run.out / "reports" / f"{stage}_full.html"
    assert path.stat().st_size < MAX_FULL_BYTES
    full, summary = embedded_report(path.read_text(encoding="utf-8")), page(run, stage)
    assert full.header.page == "full" and full.blocks[: len(summary.blocks)] == summary.blocks
    assert (full.kpis, full.see) == (summary.kpis, summary.see)
    sections = full.blocks[len(summary.blocks) :]
    tables = [s.cards[0].key.removeprefix("full.") for s in sections]
    assert tables == [t for t in FULL_TABLES[stage] if t in run.tables]  # sin secciones vacías
    for section in sections:
        titles = [c.title for c in section.cards]
        grouped = "segment" in run.tables[section.cards[0].key.removeprefix("full.")].columns
        assert not grouped or titles[0].endswith("All sessions"), titles  # ALL primero (D8)
        assert all(c.elements[0].data["rows"] for c in section.cards)


def test_full_report_marks_low_confidence_and_skips_missing_tables(report_runs: dict[str, Run]) -> None:
    eventos = embedded_report((report_runs["eventos"].out / "reports" / "paths_full.html").read_text(encoding="utf-8"))
    routes = [c for b in eventos.blocks for c in b.cards if c.key == "full.path_summary"]
    assert any(any(c.elements[0].data["low"]) for c in routes)
    assert 'class="low"' in render(eventos)
    portada = (report_runs["portada"].out / "reports" / "friction_full.html").read_text(encoding="utf-8")
    assert "funnel_summary" not in portada and "intent_validation" not in portada  # sin meta ni embudos
