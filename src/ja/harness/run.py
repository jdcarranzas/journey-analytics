"""`ja run`: corre el pipeline y guarda `tables/*.parquet`, `reports/` y `run.json` (spec 08 §3)."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import polars as pl

from ja import __version__
from ja.builder import BuildResult, build, resolve_now
from ja.config import Journey, load_config
from ja.explore import ExploreResult, run_explore
from ja.explore.base import window_days_range
from ja.framework import FrameworkResult, run_framework
from ja.friction import FrictionResult, run_friction
from ja.harness.history import read_history, write_history
from ja.paths import PathsResult, run_paths
from ja.reports import build_reports, write_reports

CORE_TABLES = (
    "sessions",
    "runs",
    "node_ranking",
    "eda_data_card",
    "step_metrics",
    "outcome_summary",
    "funnel_summary",
    "events_scored",
    "session_scores",
    "intent_validation",
    "path_summary",
    "path_entropy",
    "attribution",
    "framework_summary",
    "framework_returns",
)
DETAIL_TABLES = (
    "events",
    "eda_base",
    "eda_daily",
    "eda_session_profile",
    "eda_user_profile",
    "eda_state_weekly",
    "eda_state_stability",
    "eda_navigation_drift",
    "eda_findings",
    "eda_summary",
    "edges",
    "link_gaps",
    "friction_pairs",
    "loops",
    "session_friction",
    "engagement_by_position",
    "engagement_depth",
    "markov_absorption",
    "markov_path_states",
    "page_value",
    "segment_coverage",
)
RUN_SCHEMA = "ja-run/1"


def _iso(value: datetime | None) -> str | None:
    return value.isoformat(sep=" ") if value is not None else None


def run_tables(
    result: BuildResult,
    explore: ExploreResult,
    friction: FrictionResult,
    paths: PathsResult,
    framework: FrameworkResult | None = None,
) -> dict[str, pl.DataFrame]:
    """Todas las tablas de la corrida, también las que `output.persist` no guarda: los reportes leen de aquí."""
    available: dict[str, pl.DataFrame | None] = {
        "sessions": framework.sessions if framework else result.sessions,
        "runs": result.runs, "node_ranking": result.node_ranking,
        "events": result.events, **explore.tables(), **friction.tables(), **paths.tables(),
        **(framework.tables() if framework else {}),
        "segment_coverage": pl.concat(
            [friction.segment_coverage, paths.segment_coverage, *([framework.segment_coverage] if framework else [])]
        ),
    }  # fmt: skip
    return {name: frame for name, frame in available.items() if frame is not None}


def collect_tables(available: dict[str, pl.DataFrame], journey: Journey) -> dict[str, pl.DataFrame]:
    """Tablas a guardar según `output.persist` (core = contrato; full = también detalle)."""
    names = CORE_TABLES + (DETAIL_TABLES if journey.config.output.persist == "full" else ())
    return {name: available[name] for name in names if name in available}


def write_tables(tables: dict[str, pl.DataFrame], tables_dir: Path) -> dict[str, pl.DataFrame]:
    tables_dir.mkdir(parents=True, exist_ok=True)
    for stale in tables_dir.glob("*.parquet"):
        stale.unlink()
    for name, frame in tables.items():
        frame.write_parquet(tables_dir / f"{name}.parquet", compression="zstd")
    return tables


def _timed[T](timings: dict[str, float], name: str, stage: Callable[..., T], *args: Any) -> T:
    t0 = time.perf_counter()
    out = stage(*args)
    timings[name] = time.perf_counter() - t0
    return out


def run_pipeline(
    config_path: str | Path,
    out_dir: str | Path,
    overrides: list[dict[str, Any]] | None = None,
    run_ts: datetime | None = None,
) -> dict[str, Any]:
    """Corre las etapas disponibles y escribe la salida. Devuelve el contenido de `run.json`."""
    timings: dict[str, float] = {}
    t0 = time.perf_counter()
    journey = load_config(config_path, overrides)
    timings["config"] = time.perf_counter() - t0
    now = resolve_now(journey.config.run.now)

    t0 = time.perf_counter()
    result = build(journey, now)
    timings["builder"] = time.perf_counter() - t0

    explore = _timed(timings, "explore", run_explore, result, journey)
    friction = _timed(timings, "friction", run_friction, result, journey)
    paths = _timed(timings, "paths", run_paths, result, journey)
    framework = _timed(timings, "framework", run_framework, result, journey)
    if framework is None:
        del timings["framework"]  # sin marco no hay etapa

    t0 = time.perf_counter()
    out = Path(out_dir)
    available = run_tables(result, explore, friction, paths, framework)
    tables = write_tables(collect_tables(available, journey), out / "tables")
    timings["write"] = time.perf_counter() - t0

    data_end = result.context.data_end
    window_days = journey.config.analysis.window_days
    window = window_days_range(result.context.data_start, data_end, window_days)
    _timed(timings, "history", write_history, tables, journey, out, data_end.date(), window)

    t0 = time.perf_counter()
    history = read_history(journey, out)
    write_reports(
        build_reports({**available, **history}, journey, data_end.date().isoformat() if data_end else ""), out
    )
    timings["reports"] = time.perf_counter() - t0

    window_sessions = result.window_sessions(window_days)
    run_info: dict[str, Any] = {
        "schema": RUN_SCHEMA,
        "journey_id": journey.config.journey_id,
        "version": __version__,
        "run_ts": _iso(run_ts or datetime.now(UTC).replace(tzinfo=None, microsecond=0)),
        "now": _iso(now),
        "data_start": _iso(result.context.data_start),
        "data_end": _iso(result.context.data_end),
        "window_days": window_days,
        "window_sessions": window_sessions.height,
        "tables": {name: frame.height for name, frame in tables.items()},
        "source": asdict(result.stats),
        "timings_secs": {k: round(v, 4) for k, v in timings.items()},
        "config": journey.config.to_json_dict(),
    }
    (out / "run.json").write_text(json.dumps(run_info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return run_info
