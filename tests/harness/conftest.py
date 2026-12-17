"""Una secuencia `--seq` de eventos (`harness/seq.json`) y la corrida sola de su última fecha (JA-54, JA-55)."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from ja.cli import app


@pytest.fixture(scope="session")
def runs(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """(base, seq): la corrida sola del 2026-07-31 y la secuencia 2026-07-24, 07-31, 07-31."""
    root = tmp_path_factory.mktemp("seq")
    runner = CliRunner()
    seq = runner.invoke(app, ["run", "configs/eventos.json", "--out", str(root / "seq"), "--seq", "harness/seq.json"])
    assert seq.exit_code == 0 and "[3/3 · 2026-07-31]" in seq.output, seq.output
    single = ["run", "configs/eventos.json", "--out", str(root / "base"), "--now", "2026-07-31"]
    assert runner.invoke(app, single).exit_code == 0
    return root / "base", root / "seq"
