"""Hallazgos y resumen (JA-15): una prueba por regla, orden, números trazables y lenguaje no causal."""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from ja.explore.findings import (
    FINDING_COLUMNS,
    Finding,
    Inputs,
    anomalous_days_rule,
    build_findings,
    check_rule,
    context_rule,
    drift_rule,
    goal_rule,
    missing_days_rule,
    num,
    observable_rule,
    segment_swing_rule,
    stability_rule,
)
from ja.explore.summary import SUMMARY_COLUMNS
from tests.explore.conftest import JOURNEYS, Explored

CAUSAL = ("cause", "causes", "caused", "drives", "driven by", "leads to", "led to", "results in", "because of",
          "due to", "impact", "effect of", "makes people")  # fmt: skip
FACT_KEYS = {"journey", "config", "volume", "quality", "coverage", "nodes", "segments", "sessions", "users", "goal",
             "navigation"}  # fmt: skip

QUIET: dict[str, Any] = {
    "journey": {"window_days": 7, "window_start": "2026-05-04", "window_end": "2026-05-10"},
    "volume": {"sessions": 100.0, "users": 80.0, "missing_dates": [], "anomalous_dates": []},
    "quality": {"null_user_pct": {"value": 0.0, "unit": "pct", "status": "ok", "warn_at": 0.1, "fail_at": 1.0,
                                  "section": "source"}},
    "navigation": {"drift_weeks": []},
    "segments": {"max_weekly_channel_share_swing_pts": 4.0, "users_with_multiple_channel_values_pct": 30.0},
    "nodes": {"unstable_states": 0.0, "unstable_states_list": [], "states_appearing_late_or_ending_early": 0.0,
              "states_appearing_late_or_ending_early_list": []},
    "goal": {"goal_without_attempt_pct": 0.5},
    "users": {"users_observable_pct": 100.0, "observable_days": 30},
}  # fmt: skip
CARD = {c: {"status": "warn"} for c in ("missing_days", "anomalous_days", "navigation_drift_weeks", "unstable_states",
                                         "states_appearing_late_or_ending_early")}  # fmt: skip


def _with(**changes: Any) -> Inputs:
    facts = copy.deepcopy(QUIET)
    for path, value in changes.items():
        section, key = path.split("__")
        facts[section][key] = value
    return Inputs(CARD, facts)


@pytest.mark.parametrize(
    ("rule", "fires"),
    [
        (
            check_rule,
            _with(quality__null_user_pct={**QUIET["quality"]["null_user_pct"], "value": 2.0, "status": "fail"}),
        ),
        (missing_days_rule, _with(volume__missing_dates=["2026-05-06"])),
        (anomalous_days_rule, _with(volume__anomalous_dates=[{"date": "2026-05-07", "z": 5.5}])),
        (drift_rule, _with(navigation__drift_weeks=[{"week": "2026-05-04", "top_drift_node": "A", "flow_z": 9.1}])),
        (segment_swing_rule, _with(segments__max_weekly_channel_share_swing_pts=10.5)),
        (stability_rule, _with(nodes__unstable_states=1.0, nodes__unstable_states_list=["A"])),
        (goal_rule, _with(goal__goal_without_attempt_pct=1.5)),
        (observable_rule, _with(users__users_observable_pct=70.0)),
    ],
)
def test_each_rule_fires_and_stays_quiet(rule: Callable[[Inputs], list[Finding]], fires: Inputs) -> None:
    assert rule(Inputs(CARD, QUIET)) == []
    found = rule(fires)
    assert len(found) == 1 and found[0].headline


def test_rule_edges() -> None:
    assert segment_swing_rule(_with(segments__max_weekly_channel_share_swing_pts=10.0)) == []  # > 10, no ≥
    assert goal_rule(_with(goal__goal_without_attempt_pct=1.0)) == []
    assert goal_rule(Inputs(CARD, {**QUIET, "goal": None})) == []
    (fail,) = check_rule(_with(quality__null_user_pct={**QUIET["quality"]["null_user_pct"], "value": 2.0,
                                                       "status": "fail"}))  # fmt: skip
    assert fail.severity == "critical" and "2%" in fail.headline and "1%" in fail.headline
    (day,) = anomalous_days_rule(_with(volume__anomalous_dates=[{"date": "2026-05-07", "z": None}]))
    assert "z n/a" in day.headline and day.severity == "attention"
    assert context_rule(Inputs(CARD, QUIET))[0].type == "context"


def test_num_format() -> None:
    assert [num(7.0), num(0.2977), num(35.19), num(-4.0), num(8.1)] == ["7", "0.3", "35.19", "-4", "8.1"]


def test_reading_order_is_severity_category_id() -> None:
    card = pl.DataFrame({"check": list(CARD), "status": ["fail", "ok", "warn", "warn", "ok"]})
    facts = copy.deepcopy(QUIET)
    facts["volume"]["missing_dates"] = ["2026-05-06"]
    facts["volume"]["anomalous_dates"] = [{"date": "2026-05-07", "z": 5.5}]
    facts["users"]["users_observable_pct"] = 70.0
    facts["navigation"]["drift_weeks"] = [{"week": "2026-05-04", "top_drift_node": "A", "flow_z": 9.1}]
    found = build_findings(card, facts, "j")
    assert found.columns == FINDING_COLUMNS
    assert found["finding_id"].to_list() == [
        "volume.missing_days",  # critical
        "navigation.drift.2026-05-04",  # attention
        "context.window",  # info: context < users < volume
        "users.users_observable_pct",
        "volume.anomalous_days",
    ]


def _strings(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in (k, *_strings(v))]  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]  # pyright: ignore[reportUnknownVariableType]
    return [value] if isinstance(value, str) else []


def _numbers(value: Any) -> list[float]:
    if isinstance(value, dict):
        return [n for v in value.values() for n in _numbers(v)]  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, list):
        return [n for v in value for n in _numbers(v)]  # pyright: ignore[reportUnknownVariableType]
    return [float(value)] if isinstance(value, int | float) and not isinstance(value, bool) else []


def _traceable(token: str, known: list[float]) -> bool:
    decimals = len(token.split(".")[1]) if "." in token else 0
    return any(abs(round(k, decimals) - float(token)) < 1e-9 for k in known)


@pytest.mark.parametrize("name", JOURNEYS)
def test_every_number_in_the_brief_is_in_facts_or_findings(explored: dict[str, Explored], name: str) -> None:
    summary = explored[name].explore.eda_summary
    findings = explored[name].explore.eda_findings
    assert summary.columns == SUMMARY_COLUMNS and summary["n_findings"][0] == findings.height
    facts = json.loads(summary["facts_json"][0])
    assert set(facts) == FACT_KEYS
    text = summary["brief_markdown"][0]
    for s in sorted(set(_strings(facts)), key=len, reverse=True):  # fechas, páginas y nombres de chequeo
        text = text.replace(s, " ")
    known = _numbers(facts) + findings["value"].drop_nulls().to_list()
    tokens = re.findall(r"-?\d+(?:\.\d+)?", text)
    assert tokens, "el brief debería tener números"
    assert [t for t in tokens if not _traceable(t, known)] == []


@pytest.mark.parametrize("name", JOURNEYS)
def test_no_causal_language(explored: dict[str, Explored], name: str) -> None:
    texts = [*explored[name].explore.eda_findings["headline"], explored[name].explore.eda_summary["brief_markdown"][0]]
    for text in texts:
        lowered = text.lower()
        assert [w for w in CAUSAL if re.search(rf"\b{w}\b", lowered)] == [], text


@pytest.mark.parametrize("name", JOURNEYS)
def test_segment_check_is_per_session(explored: dict[str, Explored], name: str) -> None:
    """JA-16b: el nulo por hit es `info`; el hallazgo, si lo hay, es por sesión y no crítico en los sintéticos."""
    card = {r["check"]: r for r in explored[name].explore.eda_data_card.to_dicts()}
    ids = set(explored[name].explore.eda_findings["finding_id"])
    for segment in explored[name].journey.config.segments.columns:
        assert card[f"null_{segment}_pct"]["status"] == "info"
        assert f"quality.null_{segment}_pct" not in ids
        assert card[f"sessions_without_{segment}_pct"]["status"] in {"ok", "warn"}
    findings = explored[name].explore.eda_findings
    assert findings.filter(
        findings["finding_id"].str.contains("channel") & (findings["severity"] == "critical")
    ).is_empty()


@pytest.mark.parametrize("name", JOURNEYS)
def test_planted_truth_findings(explored: dict[str, Explored], name: str) -> None:
    truth = json.loads(Path(f"harness/synthetic/{name}_truth.json").read_text(encoding="utf-8"))
    effects = {e["id"]: e for e in truth["effects"]}
    findings = {r["finding_id"]: r for r in explored[name].explore.eda_findings.to_dicts()}
    assert effects["missing_day"]["date"] in findings["volume.missing_days"]["headline"]
    assert effects["spike_day"]["date"] in findings["volume.anomalous_days"]["headline"]
    drift_id = f"navigation.drift.{effects['drift_week']['week_start']}"
    assert effects["drift_week"]["src"] in findings[drift_id]["headline"]
