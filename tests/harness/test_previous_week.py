""" "Vs the previous week" en los KPIs (JA-55, D8): con la secuencia de JA-54 y con tablas hechas a mano."""

from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest

from ja.config import load_config
from ja.harness.reports import compare_reports
from ja.reports.model import Kpi, load_report, trace
from ja.reports.page import Source
from ja.reports.previous import with_previous
from ja.reports.render import rebuild_check

PAGES = ("explore", "friction", "paths")


def _tables(run: Path) -> dict[str, pl.DataFrame]:
    tables = {p.stem: pl.read_parquet(p) for p in (run / "tables").glob("*.parquet")}
    return tables | {f"history/{p.stem}": pl.read_parquet(p) for p in (run / "history").glob("*.parquet")}


@pytest.mark.parametrize("stage", PAGES)
def test_second_week_compares_and_traces_to_history(runs: tuple[Path, Path], stage: str) -> None:
    _, seq = runs
    report = load_report((seq / "reports" / f"{stage}.json").read_text(encoding="utf-8"))
    for kpi in report.kpis:
        assert "previous week" in kpi.sub, kpi.sub
        prev = [r for r in kpi.refs if r.key.startswith("prev.")]
        assert prev and all(r.where["as_of_date"] == "2026-07-24" for r in prev)
    assert trace(report, _tables(seq)) == []
    assert all(ok for _, ok, _ in rebuild_check(seq / "reports"))


def test_only_kpis_differ_from_a_run_without_history(runs: tuple[Path, Path]) -> None:
    base, seq = runs
    identical, report = compare_reports(base, seq)
    assert not identical
    pieces = [line for line in report if "piezas que difieren" in line]
    assert len(pieces) == len(PAGES) and all("kpis." in line and "see." not in line for line in pieces), pieces
    assert all("blocks." not in line and "header" not in line for line in pieces)


EVENTOS = load_config("configs/eventos.json")
WHERE = {"segment": "ALL", "segment_value": "ALL"}


def _source(now: tuple[float, float, float], then: tuple[float, float, float]) -> Source:
    def outcome(rate: float, low: float, high: float) -> pl.DataFrame:
        return pl.DataFrame({**{k: [v] for k, v in WHERE.items()}, "goal_rate": [rate], "goal_ci_low": [low],
                             "goal_ci_high": [high]})  # fmt: skip

    friday = pl.lit("2026-07-24").str.to_date()
    card = pl.DataFrame({"check": ["sessions"], "value": [1.0]})
    history = {"history/eda_data_card": card.with_columns(as_of_date=friday),
               "history/outcome_summary": outcome(*then).with_columns(as_of_date=friday)}  # fmt: skip
    return Source({"outcome_summary": outcome(*now), **history}, EVENTOS, "2026-07-31")


@pytest.mark.parametrize(
    ("now", "then", "said"),
    [
        ((0.30, 0.25, 0.35), (0.10, 0.08, 0.12), "up from 10.0% the previous week"),
        ((0.10, 0.08, 0.12), (0.30, 0.25, 0.35), "down from 30.0% the previous week"),
        ((0.30, 0.25, 0.35), (0.27, 0.20, 0.26), "about the same as the previous week (27.0%)"),  # se tocan
    ],
)
def test_rate_moves_only_when_intervals_do_not_touch(
    now: tuple[float, float, float], then: tuple[float, float, float], said: str
) -> None:
    src = _source(now, then)
    ref = src.ref("friction.goal_rate", **WHERE)
    kpi = Kpi(key="friction.goal_rate", label="Reach", value=ref.value, display="", sub="x", refs=[ref])
    out = with_previous(src, kpi)
    assert out.sub == f"x; {said}"
    assert [r.key for r in out.refs[1:]] == ["prev.friction.goal_rate", "friction.goal_ci_low", "friction.goal_ci_high",
                                             "prev.friction.goal_ci_low", "prev.friction.goal_ci_high"]  # fmt: skip


def test_no_previous_week_leaves_the_kpi_alone() -> None:
    src = _source((0.3, 0.25, 0.35), (0.1, 0.08, 0.12))
    same_week = Source(src.tables, EVENTOS, "2026-07-26")  # el domingo de la semana de la foto: no es anterior
    ref = same_week.ref("friction.goal_rate", **WHERE)
    kpi = Kpi(key="friction.goal_rate", label="Reach", value=ref.value, display="", sub="x", refs=[ref])
    assert same_week.previous is None and with_previous(same_week, kpi) == kpi
