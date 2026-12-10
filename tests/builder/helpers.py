"""Fuente chica escrita a mano + config mínima para tests del Builder."""

from __future__ import annotations

import copy
from datetime import datetime
from pathlib import Path
from typing import Any

import polars as pl

from ja.config import Journey, build_journey, deep_merge

BASE_CONFIG: dict[str, Any] = {
    "journey_id": "t",
    "source": {"path": "PLACEHOLDER"},
    "columns": {
        "user": "u",
        "session": "s",
        "timestamp": "ts",
        "node": "page",
        "event_id": "id",
        "order_tiebreak": "pc",
        "dwell": "dw",
    },
    "segments": {"channel": "ch"},
    "nodes": {"case_insensitive": True, "unclassified_values": ["Not Available"]},
}

SCHEMA = {
    "u": pl.String,
    "s": pl.String,
    "ts": pl.String,
    "page": pl.String,
    "id": pl.String,
    "pc": pl.Int32,
    "dw": pl.Float64,
    "ch": pl.String,
}


def hit(
    u: str | None,
    s: str | None,
    ts: str | None,
    page: str | None,
    id_: str,
    pc: int | None = None,
    dw: float | None = None,
    ch: str | None = None,
) -> dict[str, Any]:
    return {"u": u, "s": s, "ts": ts, "page": page, "id": id_, "pc": pc, "dw": dw, "ch": ch}


def make_journey(tmp_path: Path, hits: list[dict[str, Any]], **changes: Any) -> Journey:
    path = tmp_path / "source.parquet"
    pl.DataFrame(hits, schema=SCHEMA).write_parquet(path)
    data = deep_merge(copy.deepcopy(BASE_CONFIG), changes)
    data["source"]["path"] = str(path)
    return build_journey(data)


NOW = datetime(2026, 7, 31, 23, 59, 59)
