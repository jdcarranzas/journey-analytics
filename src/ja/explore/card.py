"""Filas de la data card (`eda_data_card`, spec 03 §2) y su estado contra los umbrales."""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from ja.explore.thresholds import status_for, threshold_for

CARD_COLUMNS = ["journey_id", "section", "check", "value", "unit", "status", "warn_at", "fail_at", "note"]


@dataclass(frozen=True)
class CardRow:
    section: str
    check: str
    value: float | None
    unit: str
    note: str = ""


def pct(count: int, total: int) -> float | None:
    """Porcentaje con 4 decimales; nulo si no hay denominador."""
    return round(100.0 * count / total, 4) if total else None


def of(count: int, total: int, what: str) -> str:
    return f"{count} of {total} {what}"


def card_frame(rows: list[CardRow], journey_id: str, segments: tuple[str, ...]) -> pl.DataFrame:
    """Data card con estado `ok` / `warn` / `fail` / `info` según `ja.explore.thresholds`."""
    records: list[dict[str, object]] = []
    for row in rows:
        limits = threshold_for(row.check, segments)
        records.append(
            {
                "journey_id": journey_id, "section": row.section, "check": row.check, "value": row.value,
                "unit": row.unit, "status": status_for(row.value, limits),
                "warn_at": limits[0] if limits else None, "fail_at": limits[1] if limits else None, "note": row.note,
            }
        )  # fmt: skip
    schema = {
        "journey_id": pl.String, "section": pl.String, "check": pl.String, "value": pl.Float64, "unit": pl.String,
        "status": pl.String, "warn_at": pl.Float64, "fail_at": pl.Float64, "note": pl.String,
    }  # fmt: skip
    return pl.DataFrame(records, schema=schema, orient="row").select(CARD_COLUMNS)
