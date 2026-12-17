"""Verificadores independientes (spec 08 §4): segundas implementaciones simples que exigen 0 diferencias."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from ja.harness.verifiers.builder import expected_events, expected_tables, group_hits
from ja.harness.verifiers.quality import truth_problems

Row = dict[str, Any]
EXAMPLES = 5
SKIP = {"journey_id", "user_id", "session_id"}
# Columnas del marco de etapas: las recalcula su propio verificador (`ja verify framework`, JA-50), no el del Builder.
FRAMEWORK_COLUMNS = {
    "entry_group", "entry_stage", "max_stage", "stage_gain", "stage_moves_back", "read_pages",
    "reached_next_action", "next_action_step", "consumer_state", "assist_mode", "journey_type",
}  # fmt: skip
EVENT_COLUMNS = ("hit_id", "prev_state", "next_state", "secs_to_next", "is_entry", "same_ts_as_prev")


def _load_rows(path: Path) -> list[Row]:
    """Única dependencia de Polars: leer el parquet (E/S). El cálculo es Python puro."""
    import polars as pl

    return pl.read_parquet(path).to_dicts()


def same(a: Any, b: Any) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
    return a == b


def diff_table(name: str, expected: dict[Any, Row], actual: dict[Any, Row], columns: list[str]) -> list[str]:
    """Llaves que faltan o sobran y, por columna, cuántas filas difieren (con hasta 5 ejemplos)."""
    lines: list[str] = []
    missing, extra = expected.keys() - actual.keys(), actual.keys() - expected.keys()
    if missing or extra:
        lines.append(
            f"{name}: {len(missing)} filas faltan y {len(extra)} sobran (p. ej. {sorted(missing | extra)[:3]})"
        )
    common = sorted(expected.keys() & actual.keys())
    for column in columns:
        if common and column not in expected[common[0]]:
            lines.append(f"{name}.{column}: el verificador no la recalcula")
            continue
        bad = [k for k in common if not same(expected[k][column], actual[k][column])]
        if bad:
            lines.append(f"{name}.{column}: {len(bad)} filas difieren")
            lines += [
                f"    {k}: esperado={expected[k][column]!r} builder={actual[k][column]!r}" for k in bad[:EXAMPLES]
            ]
    return lines


def truth_path(config: Row) -> Path:
    source = Path(config["source"]["path"])
    return source.with_name(f"{source.stem}_truth.json")


def verify_builder(run_dir: str | Path, truth: str | Path | None = None) -> tuple[bool, list[str]]:
    """Recalcula `events` (orden, derivados), `runs` y `sessions` desde los hits y compara; luego la verdad plantada."""
    run_dir = Path(run_dir)
    info = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    tables = run_dir / "tables"
    if not (tables / "events.parquet").is_file():
        return False, ["falta tables/events.parquet: el verificador necesita `output.persist = full`"]
    events = _load_rows(tables / "events.parquet")
    config = info["config"]
    runs, sessions = expected_tables(events, config)
    actual_events = {(e["user_id"], e["session_id"], e["hit_idx"]): e for e in events}
    actual_runs = {(r["user_id"], r["session_id"], r["run_idx"]): r for r in _load_rows(tables / "runs.parquet")}
    session_rows = _load_rows(tables / "sessions.parquet")
    actual_sessions = {(s["user_id"], s["session_id"]): s for s in session_rows}
    report = diff_table("events", expected_events(group_hits(events)), actual_events, list(EVENT_COLUMNS))
    report += diff_table("runs", runs, actual_runs, [c for c in next(iter(actual_runs.values())) if c not in SKIP])
    report += diff_table(
        "sessions", sessions, actual_sessions, [c for c in session_rows[0] if c not in SKIP | FRAMEWORK_COLUMNS]
    )
    truth_file = Path(truth) if truth else truth_path(config)
    if truth_file.is_file():
        truth_data = json.loads(truth_file.read_text(encoding="utf-8"))
        report += truth_problems(truth_data, info["source"], events, len(session_rows))
        checked = f"verdad plantada: {truth_file.as_posix()}"
    else:
        checked = "verdad plantada: no hay _truth.json (se omite)"
    summary = f"events {len(events)} · runs {len(runs)} · sessions {len(sessions)} · {checked}"
    n_diffs = sum(not line.startswith(" ") for line in report)
    return n_diffs == 0, [summary, *report, f"RESULT: {n_diffs} DIFFERENCES"]
