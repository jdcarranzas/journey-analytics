"""Historial semanal (JA-52, spec 07 §2): `<out>/history/<tabla>.parquet`, aparte de `tables/` (D5).

Foto semanal: cada corrida agrega sus filas con `as_of_date` (último día con datos), `window_start` y `window_days`;
correr de nuevo una fecha de la misma semana lunes–domingo reemplaza la foto entera de esa semana (D6). Cada archivo se
escribe a un temporal y se renombra: una corrida que falla a mitad no deja temporales ni archivos a medias.

Merge por sesión (JA-53): `events_scored` y `session_scores` traen las sesiones que inician en la ventana de la corrida;
esas sesiones reemplazan sus filas (D7) y las demás quedan. Cada sesión aparece una vez, con el `as_of_date` de la
corrida que la puntuó. La base (`sessions`, `runs`, `node_ranking`) no va al historial.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path

import polars as pl

from ja.config import Journey

# Las "foto semanal" de spec 07 §1.2.
SNAPSHOT_TABLES = (
    "eda_data_card",
    "step_metrics",
    "outcome_summary",
    "funnel_summary",
    "intent_validation",
    "path_summary",
    "attribution",
    "path_entropy",
    "framework_summary",
    "framework_returns",
)
SESSION_TABLES = ("events_scored", "session_scores")
SESSION_KEY = ["user_id", "session_id"]
HISTORY_COLUMNS = ("as_of_date", "window_start", "window_days")


def keeps_history(journey: Journey) -> bool:
    """Sin historial si la corrida es muestreada o si `output.history = false`."""
    return journey.config.output.history and journey.config.run.sample_pct is None


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def write_atomic(frame: pl.DataFrame, path: Path) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    try:
        frame.write_parquet(tmp, compression="zstd")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def stamp(frame: pl.DataFrame, as_of: date, window: tuple[date, date]) -> pl.DataFrame:
    days = (window[1] - window[0]).days + 1
    return frame.with_columns(
        as_of_date=pl.lit(as_of, pl.Date), window_start=pl.lit(window[0], pl.Date), window_days=pl.lit(days, pl.Int32)
    )


def add_snapshot(old: pl.DataFrame | None, new: pl.DataFrame, as_of: date) -> pl.DataFrame:
    """La foto `new` (de `as_of`) reemplaza la de su semana en `old`; las demás semanas quedan por `as_of_date`."""
    if old is None:
        return new
    week = week_start(as_of)
    kept = old.filter(pl.col("as_of_date").dt.truncate("1w") != pl.lit(week, pl.Date))
    combined = pl.concat([kept, new], how="diagonal_relaxed")
    return combined.with_row_index("_i").sort("as_of_date", "_i").drop("_i")


def merge_sessions(old: pl.DataFrame | None, new: pl.DataFrame) -> pl.DataFrame:
    """Las sesiones de `new` reemplazan sus filas de `old`; las otras sesiones de `old` quedan, antes que las nuevas."""
    if old is None:
        return new
    kept = old.join(new.select(SESSION_KEY).unique(), on=SESSION_KEY, how="anti")
    return pl.concat([kept, new], how="diagonal_relaxed")


def write_history(
    tables: Mapping[str, pl.DataFrame], journey: Journey, out: Path, as_of: date, window: tuple[date, date]
) -> list[str]:
    """Agrega la foto de la corrida a `<out>/history/`. Devuelve las tablas escritas."""
    if not keeps_history(journey):
        return []
    target = out / "history"
    target.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    for name in (*SNAPSHOT_TABLES, *SESSION_TABLES):
        if name not in tables:
            continue
        path = target / f"{name}.parquet"
        old = pl.read_parquet(path) if path.exists() else None
        new = stamp(tables[name], as_of, window)
        write_atomic(merge_sessions(old, new) if name in SESSION_TABLES else add_snapshot(old, new, as_of), path)
        written.append(name)
    return written


def read_history(journey: Journey, out: Path) -> dict[str, pl.DataFrame]:
    """Las fotos semanales de `<out>/history/` como `history/<tabla>`, para "vs the previous week" (JA-55)."""
    if not keeps_history(journey):
        return {}
    paths = [out / "history" / f"{name}.parquet" for name in SNAPSHOT_TABLES]
    return {f"history/{p.stem}": pl.read_parquet(p) for p in paths if p.exists()}
