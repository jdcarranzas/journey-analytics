"""Los 4 journeys sintéticos corridos una vez por sesión de tests, con sus reportes y sus tablas leídas de disco."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import polars as pl
import pytest

from ja.harness.run import run_pipeline

JOURNEYS = ("eventos", "portada", "articulos", "guia")


@dataclass
class Run:
    out: Path
    tables: dict[str, pl.DataFrame]


@pytest.fixture(scope="session")
def report_runs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Run]:
    runs: dict[str, Run] = {}
    for name in JOURNEYS:
        out = tmp_path_factory.mktemp(name)
        run_pipeline(f"configs/{name}.json", out, [{"run": {"now": "2026-07-31"}}])
        tables = {p.stem: pl.read_parquet(p) for p in (out / "tables").glob("*.parquet")}
        runs[name] = Run(out, tables)
    return runs
