"""`ja check-history` y `ja check-window` (JA-54, spec 08 §3).

`check_history(base, seq)`: `seq` es una salida escrita por `ja run --seq` (varias corridas sobre la misma carpeta) y
`base`, una corrida sola de la última fecha. El historial de `seq` tiene una foto por semana, la más reciente igual a
la de `base`; las tablas por sesión no repiten sesiones y sus filas recientes son las de `base`; `tables/` es igual en
las dos; no quedan temporales.

`check_window(dir)`: Explore, Friction, Paths y el marco cuentan solo las sesiones que empiezan en la ventana
(`run.json`: `data_end` y `window_days`); el Builder guarda toda la historia.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl

from ja.harness.compare import compare
from ja.harness.history import SESSION_KEY, SESSION_TABLES, SNAPSHOT_TABLES

ALL = "ALL"
EPOCH = date(1970, 1, 1)


def _read(path: Path) -> pl.DataFrame | None:
    return pl.read_parquet(path) if path.exists() else None


def _weeks(frame: pl.DataFrame) -> list[date]:
    return sorted(frame["as_of_date"].unique().to_list())


def _snapshot_problems(name: str, base: pl.DataFrame, seq: pl.DataFrame, weeks: int | None) -> list[str]:
    days = _weeks(seq)
    mondays = [d - timedelta(days=d.weekday()) for d in days]
    out: list[str] = []
    if len(set(mondays)) != len(mondays):
        out.append(f"{name}: más de una foto en la misma semana ({', '.join(map(str, days))})")
    if weeks is not None and len(days) != weeks:
        out.append(f"{name}: {len(days)} fotos; se esperaban {weeks}")
    (last,) = _weeks(base) or [None]
    if last is None or days[-1] != last:
        out.append(f"{name}: la foto más reciente es {days[-1]}; la corrida sola es {last}")
    elif not seq.filter(pl.col("as_of_date") == last).equals(base):
        out.append(f"{name}: la foto de {last} no es igual a la de la corrida sola")
    return out


def _session_problems(name: str, base: pl.DataFrame, seq: pl.DataFrame) -> list[str]:
    out: list[str] = []
    per_session = seq.group_by(SESSION_KEY).agg(pl.col("as_of_date").n_unique().alias("n"))
    if (mixed := per_session.filter(pl.col("n") > 1).height) > 0:
        out.append(f"{name}: {mixed} sesiones con filas de más de una corrida")
    key = [*SESSION_KEY, *(["step_position"] if "step_position" in seq.columns else [])]
    if (dup := seq.select(key).is_duplicated().sum()) > 0:
        out.append(f"{name}: {dup} filas repetidas por {' + '.join(key)}")
    recent = seq.join(base.select(SESSION_KEY).unique(), on=SESSION_KEY, how="semi")
    if not recent.equals(base):
        out.append(f"{name}: las filas de las sesiones re-puntuadas no son las de la corrida sola")
    return out


def check_history(base_dir: str | Path, seq_dir: str | Path, weeks: int | None = None) -> tuple[bool, list[str]]:
    base, seq = Path(base_dir), Path(seq_dir)
    problems: list[str] = []
    same, _ = compare(base, seq, skip_reports=True)
    if not same:
        problems.append("tables/: la secuencia no deja las mismas tablas que la corrida sola")
    stray = sorted(p.name for p in (seq / "history").iterdir() if p.name.startswith(".") or p.suffix != ".parquet")
    problems += [f"history/: archivo sobrante {name}" for name in stray]
    checked = 0
    for name in (*SNAPSHOT_TABLES, *SESSION_TABLES):
        b, s = _read(base / "history" / f"{name}.parquet"), _read(seq / "history" / f"{name}.parquet")
        if b is None and s is None:
            continue
        checked += 1
        if b is None or s is None:
            problems.append(f"{name}: está en {'la secuencia' if b is None else 'la corrida sola'} y no en la otra")
        elif name in SESSION_TABLES:
            problems += _session_problems(name, b, s)
        else:
            problems += _snapshot_problems(name, b, s, weeks)
    report = [f"{checked} tablas del historial revisadas", *(f"  {p}" for p in problems)]
    return not problems, [*report, "RESULT: OK" if not problems else f"RESULT: {len(problems)} PROBLEM(S)"]


def _window(run: dict[str, Any]) -> datetime:
    end = datetime.fromisoformat(run["data_end"]).date()
    days = run["window_days"]
    start = datetime.fromisoformat(run["data_start"])
    return start if days is None else max(start, datetime.combine(end - timedelta(days=days - 1), datetime.min.time()))


def _counts(tables: dict[str, pl.DataFrame], window: pl.DataFrame, start: datetime) -> list[tuple[str, int, int]]:
    """(qué, valor en la tabla, esperado desde las sesiones de la ventana)."""
    n = window.height
    out: list[tuple[str, int, int]] = []
    if (t := tables.get("outcome_summary")) is not None:
        out.append(
            ("friction · outcome_summary ALL sessions", t.filter(pl.col("segment") == ALL)["sessions"].item(), n)
        )
    if (t := tables.get("eda_session_profile")) is not None:
        out.append(("explore · eda_session_profile rows", t.height, n))
    if (t := tables.get("eda_daily")) is not None:  # Explore mira todo el tráfico (spec 03): se revisan sus días
        first: int = t.select(pl.col("date").min().cast(pl.Int32)).item()  # días desde 1970-01-01
        out.append(("explore · eda_daily first day (days since 1970)", first, (start.date() - EPOCH).days))
    if (t := tables.get("framework_summary")) is not None:
        rows = t.filter((pl.col("segment") == ALL) & (pl.col("view") == "in_framework"))
        out.append(("framework · in_framework base_sessions", rows["base_sessions"].item(), n))
    if (t := tables.get("path_summary")) is not None:
        for goal, total in t.filter(pl.col("segment") == ALL).group_by("goal").agg(pl.col("sessions").sum()).rows():
            column = f"returned__{goal}" if f"returned__{goal}" in window.columns else "achieved_primary_goal"
            out.append((f"paths · path_summary ALL {goal} sessions", total, int(window[column].is_not_null().sum())))
    return out


def check_window(run_dir: str | Path) -> tuple[bool, list[str]]:
    run = Path(run_dir)
    info = json.loads((run / "run.json").read_text(encoding="utf-8"))
    tables = {p.stem: pl.read_parquet(p) for p in (run / "tables").glob("*.parquet")}
    start = _window(info)
    sessions = tables["sessions"]
    window = sessions.filter(pl.col("session_start") >= start)
    problems: list[str] = []
    earlier = datetime.fromisoformat(info["data_start"]) < start
    if earlier and sessions.height == window.height:
        problems.append("builder · sessions: no guarda las sesiones de antes de la ventana")
    if window.height != info["window_sessions"]:
        problems.append(f"run.json window_sessions = {info['window_sessions']}; en la ventana hay {window.height}")
    for name in SESSION_TABLES:
        if (t := tables.get(name)) is not None:
            extra = t.select(SESSION_KEY).unique().join(window.select(SESSION_KEY), on=SESSION_KEY, how="anti").height
            if extra:
                problems.append(f"friction · {name}: {extra} sesiones fuera de la ventana")
    checks = _counts(tables, window, start)
    problems += [f"{what} = {got}; se esperaban {want}" for what, got, want in checks if got != want]
    head = f"ventana desde {start.date()}: {window.height} de {sessions.height} sesiones; {len(checks) + 2} conteos"
    return not problems, [head, *(f"  {p}" for p in problems), "RESULT: OK" if not problems else
                          f"RESULT: {len(problems)} PROBLEM(S)"]  # fmt: skip
