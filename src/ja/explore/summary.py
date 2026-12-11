"""Resumen de Explore (`eda_summary`, spec 03 §7): `facts_json`, `brief_markdown` y `n_findings`.

`facts_json` junta los números que un agente puede usar para redactar: journey, config, volumen, calidad, cobertura,
nodos, segmentos, sesiones, usuarios, meta y navegación. Sale de la data card (por sección) y de las tablas de Explore.
`brief_markdown` lista los hallazgos en orden de lectura, separados por tipo: contexto, problemas de datos, caveats y
comportamiento. No agrega números que no estén en `facts_json` o en `eda_findings.value`.
"""

from __future__ import annotations

import json
import math
from datetime import date
from typing import Any

import polars as pl

from ja.config import Journey
from ja.explore.profiles import OBSERVABLE_DAYS
from ja.explore.stability import LATE_OR_EARLY, UNSTABLE, flagged_states

SUMMARY_COLUMNS = ["journey_id", "facts_json", "brief_markdown", "n_findings"]
BRIEF_GROUPS = (
    ("context", "Context"),
    ("data_issue", "Data issues"),
    ("caveat", "Caveats"),
    ("insight", "Behavior"),
)


def _z(*values: float | None) -> float | None:
    """El z de mayor valor absoluto, a 2 decimales; nulo si no hay o si alguno es infinito (MAD = 0)."""
    present = [v for v in values if v is not None]
    if not present or not all(math.isfinite(v) for v in present):
        return None
    return round(max(present, key=abs), 2)


def _section(card: pl.DataFrame, *sections: str) -> dict[str, Any]:
    return {r["check"]: r["value"] for r in card.filter(pl.col("section").is_in(sections)).iter_rows(named=True)}


def build_facts(
    journey: Journey,
    window: tuple[date, date],
    card: pl.DataFrame,
    daily: pl.DataFrame,
    stability: pl.DataFrame,
    drift: pl.DataFrame,
) -> dict[str, Any]:
    config = journey.config
    primary = config.primary_goal()
    quality = {
        r["check"]: {k: r[k] for k in ("value", "unit", "status", "warn_at", "fail_at", "section")}
        for r in card.filter(pl.col("section").is_in(["source", "quality"])).iter_rows(named=True)
    }
    anomalous = daily.filter(pl.col("is_anomalous"))
    drift_weeks = drift.filter(pl.col("is_drift_week") & pl.col("complete_week"))
    goal = _section(card, "goal")
    return {
        "journey": {
            "journey_id": config.journey_id, "kind": journey.derived.journey_kind,
            "window_start": window[0].isoformat(), "window_end": window[1].isoformat(),
            "window_days": (window[1] - window[0]).days + 1,
        },
        "config": {
            "segments": list(config.segments.columns), "node_cap": config.nodes.top_n_by_users,
            "primary_goal": primary.name if primary else None, "seed": config.run.seed,
        },
        "volume": {
            **_section(card, "size", "time"),
            "missing_dates": [d.isoformat() for d in daily.filter(pl.col("is_missing"))["date"]],
            "anomalous_dates": [
                {"date": r["date"].isoformat(), "z": _z(r["sessions_z"], r["hits_z"])}
                for r in anomalous.iter_rows(named=True)
            ],
        },
        "quality": quality,
        "coverage": _section(card, "coverage"),
        "nodes": {
            **_section(card, "content", "stability"),
            "unstable_states_list": flagged_states(stability, UNSTABLE),
            "states_appearing_late_or_ending_early_list": flagged_states(stability, LATE_OR_EARLY),
        },
        "segments": _section(card, "segments"),
        "sessions": _section(card, "sessions"),
        "users": {**_section(card, "users"), "observable_days": OBSERVABLE_DAYS},
        "goal": goal or None,
        "navigation": {
            **_section(card, "navigation"),
            "drift_weeks": [
                {"week": r["week"].isoformat(), "top_drift_node": r["top_drift_node"], "flow_z": _z(r["flow_z"])}
                for r in drift_weeks.iter_rows(named=True)
            ],
        },
    }  # fmt: skip


def brief_markdown(journey_id: str, findings: pl.DataFrame) -> str:
    lines = [f"# Explore brief: {journey_id}", "", "Descriptive only: every line describes an association in the data."]
    for kind, title in BRIEF_GROUPS:
        group = findings.filter(pl.col("type") == kind)
        if group.is_empty():
            continue
        lines += ["", f"## {title}", ""]
        lines += [f"- [{r['severity']}] {r['headline']}" for r in group.iter_rows(named=True)]
    return "\n".join(lines) + "\n"


def build_summary(journey_id: str, facts: dict[str, Any], findings: pl.DataFrame) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "journey_id": [journey_id],
            "facts_json": [json.dumps(facts, ensure_ascii=False, sort_keys=True)],
            "brief_markdown": [brief_markdown(journey_id, findings)],
            "n_findings": [findings.height],
        },
        schema={"journey_id": pl.String, "facts_json": pl.String, "brief_markdown": pl.String, "n_findings": pl.Int64},
    ).select(SUMMARY_COLUMNS)
