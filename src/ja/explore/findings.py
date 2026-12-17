"""Hallazgos de Explore (`eda_findings`, spec 03 §7): una oración por regla, a partir de los números.

Cada regla mira la data card y las tablas de Explore y devuelve 0 o más hallazgos. Los textos van en inglés (decisión
D5) y se redactan como asociación, nunca como causa. Todo número de un `headline` sale de `facts_json` (ver
`summary.py`) o del `value` del propio hallazgo, con el formato de `num`.

Severidad: la del chequeo de la card (`fail` → `critical`, `warn` → `attention`, el resto → `info`), salvo que la regla
diga otra. Orden de lectura: severidad → categoría → `finding_id`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import polars as pl

FINDING_COLUMNS = ["journey_id", "finding_id", "category", "type", "severity", "headline", "metric", "value", "section"]
SEVERITY_ORDER = {"critical": 0, "attention": 1, "info": 2}
SEVERITY_BY_STATUS = {"fail": "critical", "warn": "attention"}
CHECK_SECTIONS = ("source", "quality")
SWING_FINDING_PTS = 10.0
GOAL_WITHOUT_ATTEMPT_PCT = 1.0


def num(value: float) -> str:
    """Número para un texto: entero si lo es; si no, 2 decimales sin ceros sobrantes."""
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _count(n: float, word: str) -> str:
    return f"{num(n)} {word}" + ("" if n == 1 else "s")


def _verb(n: float, one: str, many: str) -> str:
    return one if n == 1 else many


def amount(value: float, unit: str) -> str:
    return f"{num(value)}%" if unit == "pct" else f"{num(value)} {unit}"


@dataclass(frozen=True)
class Finding:
    finding_id: str
    category: str
    type: str
    severity: str
    headline: str
    metric: str
    value: float | None
    section: str


@dataclass(frozen=True)
class Inputs:
    """Lo que leen las reglas: la card por chequeo y los hechos de `facts_json`."""

    card: dict[str, dict[str, Any]]
    facts: dict[str, Any]


def _severity(status: str) -> str:
    return SEVERITY_BY_STATUS.get(status, "info")


def context_rule(x: Inputs) -> list[Finding]:
    j, v = x.facts["journey"], x.facts["volume"]
    text = (
        f"The window covers {num(j['window_days'])} days ({j['window_start']} to {j['window_end']}) with "
        f"{num(v['sessions'])} sessions from {num(v['users'])} users."
    )
    return [Finding("context.window", "context", "context", "info", text, "sessions", v["sessions"], "size")]


def check_rule(x: Inputs) -> list[Finding]:
    """Chequeos de fuente y calidad en `warn` o `fail`."""
    out: list[Finding] = []
    for check, row in x.facts["quality"].items():
        if row["status"] not in SEVERITY_BY_STATUS:
            continue
        limit = row["fail_at"] if row["status"] == "fail" else row["warn_at"]
        text = (
            f"Data check {check} is {amount(row['value'], row['unit'])}, at or above its {row['status']} level of "
            f"{amount(limit, row['unit'])}. Numbers that depend on it should be read with care."
        )
        severity = _severity(row["status"])
        out.append(Finding(f"quality.{check}", "quality", "data_issue", severity, text, check, row["value"],
                           row["section"]))  # fmt: skip
    return out


def missing_days_rule(x: Inputs) -> list[Finding]:
    dates = x.facts["volume"]["missing_dates"]
    if not dates:
        return []
    text = f"{_count(len(dates), 'day')} in the window {_verb(len(dates), 'has', 'have')} no data: {', '.join(dates)}."
    status = x.card["missing_days"]["status"]
    return [Finding("volume.missing_days", "volume", "data_issue", _severity(status), text, "missing_days",
                    float(len(dates)), "time")]  # fmt: skip


def anomalous_days_rule(x: Inputs) -> list[Finding]:
    days = x.facts["volume"]["anomalous_dates"]
    if not days:
        return []
    listed = ", ".join(f"{d['date']} (robust z {num(d['z']) if d['z'] is not None else 'n/a'})" for d in days)
    has = _verb(len(days), "has", "have")
    text = f"{_count(len(days), 'day')} {has} unusual traffic against the expected level: {listed}."
    status = x.card["anomalous_days"]["status"]
    return [Finding("volume.anomalous_days", "volume", "insight", _severity(status), text, "anomalous_days",
                    float(len(days)), "time")]  # fmt: skip


def drift_rule(x: Inputs) -> list[Finding]:
    status = x.card["navigation_drift_weeks"]["status"]
    out: list[Finding] = []
    for w in x.facts["navigation"]["drift_weeks"]:
        z = num(w["flow_z"]) if w["flow_z"] is not None else "n/a"
        text = (
            f"Navigation changed in the week of {w['week']}: where people go from {w['top_drift_node']} moved away "
            f"from the window pattern (flow z {z}). This goes with a new or changed link, not with "
            "a shift in the traffic mix."
        )
        out.append(Finding(f"navigation.drift.{w['week']}", "navigation", "insight", _severity(status), text,
                           "flow_z", w["flow_z"], "navigation"))  # fmt: skip
    return out


def segment_swing_rule(x: Inputs) -> list[Finding]:
    out: list[Finding] = []
    for check, value in x.facts["segments"].items():
        if not check.startswith("max_weekly_") or value is None or value <= SWING_FINDING_PTS:
            continue
        segment = check.removeprefix("max_weekly_").removesuffix("_share_swing_pts")
        text = (
            f"The weekly mix of {segment} moved by up to {num(value)} points between two complete weeks. Such jumps "
            "usually go with a campaign or a tracking change rather than with a change in behavior."
        )
        out.append(Finding(f"segments.{check}", "segments", "caveat", "attention", text, check, value, "segments"))
    return out


def stability_rule(x: Inputs) -> list[Finding]:
    out: list[Finding] = []
    nodes = x.facts["nodes"]
    rules = (
        ("unstable_states", "has gaps, is volatile or shifts level week to week",
         "have gaps, are volatile or shift level week to week"),
        ("states_appearing_late_or_ending_early", "starts late or ends early in the window",
         "start late or end early in the window"),
    )  # fmt: skip
    for check, one, many in rules:
        value, names = nodes[check], nodes[f"{check}_list"]
        if not value:
            continue
        trend = _verb(value, "Its trend", "Their trends")
        text = (
            f"{_count(value, 'page')} {_verb(value, one, many)}: {', '.join(names)}. "
            f"{trend} may reflect tracking, not visitors."
        )
        status = x.card[check]["status"]
        out.append(Finding(f"stability.{check}", "stability", "caveat", _severity(status), text, check, value,
                           "stability"))  # fmt: skip
    return out


def goal_rule(x: Inputs) -> list[Finding]:
    goal = x.facts["goal"]
    value = goal.get("goal_without_attempt_pct") if goal else None
    if value is None or value <= GOAL_WITHOUT_ATTEMPT_PCT:
        return []
    text = (
        f"{num(value)}% of the sessions that reach the goal never pass through an attempt page. The goal or attempt "
        "pages may be tagged incompletely."
    )
    return [Finding("goal.goal_without_attempt_pct", "goal", "data_issue", "attention", text,
                    "goal_without_attempt_pct", value, "goal")]  # fmt: skip


def observable_rule(x: Inputs) -> list[Finding]:
    users = x.facts["users"]
    value = users.get("users_observable_pct")
    if value is None or value >= 100:
        return []
    text = (
        f"Only {num(value)}% of the users were first seen {num(users['observable_days'])} or more days before the end "
        "of the data; sessions per user use only those users."
    )
    return [Finding("users.users_observable_pct", "users", "caveat", "info", text, "users_observable_pct", value,
                    "users")]  # fmt: skip


RULES: tuple[Callable[[Inputs], list[Finding]], ...] = (
    context_rule, check_rule, missing_days_rule, anomalous_days_rule, drift_rule, segment_swing_rule, stability_rule,
    goal_rule, observable_rule,
)  # fmt: skip


def build_findings(card: pl.DataFrame, facts: dict[str, Any], journey_id: str) -> pl.DataFrame:
    inputs = Inputs({r["check"]: r for r in card.to_dicts()}, facts)
    found = [f for rule in RULES for f in rule(inputs)]
    found.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.category, f.finding_id))
    schema = dict.fromkeys(FINDING_COLUMNS, pl.String) | {"value": pl.Float64}
    rows = [{"journey_id": journey_id, **f.__dict__} for f in found]
    return pl.DataFrame(rows, schema=schema, orient="row").select(FINDING_COLUMNS)
