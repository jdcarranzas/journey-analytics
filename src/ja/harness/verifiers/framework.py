"""Verificador independiente del marco de etapas (spec 08 §4, JA-50).

Segunda implementación, en Python puro y sin código de `ja.framework`: lee `runs`, `sessions`, `framework_summary`,
`framework_returns` y la config efectiva de `run.json`, y recalcula

- por sesión, desde las rutas con su tiempo (`runs`), las columnas de etapa y el tipo de journey (spec 06 §2–§3 con
  las precisiones de D3 y D4 de la tanda 07), comparadas contra `sessions` en **toda** la historia;
- en `ALL`, sobre la ventana, cada fila de `framework_summary` y la de `framework_returns`, con su propio Wilson.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime
from itertools import pairwise
from pathlib import Path
from typing import Any

from ja.harness.verifiers import diff_table, same
from ja.harness.verifiers.friction import ALL, EXAMPLES, _rows, _wilson, window_keys  # pyright: ignore[reportPrivateUsage]

Row = dict[str, Any]
Key = tuple[str, str]
COLUMNS = ("entry_group", "entry_stage", "max_stage", "stage_gain", "stage_moves_back", "read_pages",
           "reached_next_action", "next_action_step", "consumer_state", "assist_mode", "journey_type")  # fmt: skip
MODES = ("content", "assistant", "hybrid", "none")
TYPES = ("High-value", "Friction", "Unresolved", "Exploratory", "Quick answer")


def _journey_type(row: Row, fw: Row) -> str:
    gain = row["stage_gain"] or 0
    if row["reached_next_action"]:
        return "High-value"
    if row["stage_moves_back"] >= fw["friction_min_backtracks"] and gain <= 0:
        return "Friction"
    if row["read_pages"] == 0:
        return "Unresolved"
    if gain > 0 or row["read_pages"] >= fw["explore_min_pages"]:
        return "Exploratory"
    if fw["quick_answer"] and row["read_pages"] == 1:
        return "Quick answer"
    return "Unresolved"


def expected_session(steps: list[tuple[int, str, float | None]], fw: Row) -> Row | None:
    """Columnas del marco de una sesión desde sus pasos (run_idx, página, segundos); None si no toca el marco."""
    ladder = list(fw["stages"])
    stage_of = {node: stage for stage, nodes in fw["stages"].items() for node in nodes}
    group_of = {node: group for group, nodes in [*fw["stages"].items(), *fw["lateral"].items()] for node in nodes}
    in_fw = [p for _, p, _ in steps if p in group_of or p in fw["next_action_nodes"] or p in fw["assistant_nodes"]]
    if not in_fw:
        return None
    groups = [group_of[p] for _, p, _ in steps if p in group_of]
    ladder_steps = [ladder.index(stage_of[p]) for _, p, _ in steps if p in stage_of]
    read = {p for _, p, secs in steps if p in group_of and secs is not None and secs >= fw["min_read_secs"]}
    read_levels = [ladder.index(stage_of[p]) for p in read if p in stage_of]
    entry = ladder_steps[0] if ladder_steps else None
    top = max(read_levels) if read_levels else None
    next_steps = [i for i, p, _ in steps if p in fw["next_action_nodes"]]
    assisted = any(p in fw["assistant_nodes"] for _, p, _ in steps)
    state_of: dict[str, str] = {}
    for state, stages in fw["states"].items():
        for stage in stages:
            state_of.setdefault(stage, state)
    if next_steps:
        state = fw["next_action_state"]
    else:
        state = state_of.get(ladder[top], fw["start_state"]) if top is not None else fw["start_state"]
    mode = {(True, True): "hybrid", (True, False): "content", (False, True): "assistant"}.get(
        (bool(read), assisted), "none"
    )
    row: Row = {
        "entry_group": groups[0] if groups else None,
        "entry_stage": ladder[entry] if entry is not None else None,
        "max_stage": ladder[top] if top is not None else None,
        "stage_gain": top - entry if top is not None and entry is not None else None,
        "stage_moves_back": sum(b < a for a, b in pairwise(ladder_steps)),
        "read_pages": len(read),
        "reached_next_action": 1 if next_steps else 0,
        "next_action_step": min(next_steps) if next_steps else None,
        "consumer_state": state,
        "assist_mode": mode,
    }
    row["journey_type"] = _journey_type(row, fw)
    return row


def _rate_row(view: str, category: str, k: int, n: int, floor: int) -> Row:
    low, high = _wilson(k, n) if n else (None, None)
    return {"view": view, "category": category, "sessions": k, "base_sessions": n, "share": k / n if n else None,
            "ci_low": low, "ci_high": high, "low_confidence": n < floor}  # fmt: skip


def expected_summary(window: list[Row], fw: Row, returns: str, floor: int) -> dict[tuple[str, str], Row]:
    inside = [r for r in window if r["journey_type"] is not None]
    rows = [_rate_row("in_framework", "in_framework", len(inside), len(window), floor)]
    states = list(dict.fromkeys([fw["start_state"], *fw["states"], fw["next_action_state"]]))
    for view, categories in (("journey_type", TYPES), ("consumer_state", states), ("assist_mode", MODES)):
        rows += [_rate_row(view, c, sum(r[view] == c for r in inside), len(inside), floor) for c in categories]
    for stage in fw["stages"]:
        entered = [r for r in inside if r["entry_stage"] == stage]
        rows.append(_rate_row("next_action_by_entry_stage", stage, sum(r["reached_next_action"] for r in entered),
                              len(entered), floor))  # fmt: skip
    for mode in MODES:
        in_mode = [r for r in inside if r["assist_mode"] == mode]
        rows.append(_rate_row("next_action_by_assist_mode", mode, sum(r["reached_next_action"] for r in in_mode),
                              len(in_mode), floor))  # fmt: skip
        seen = [r[returns] for r in in_mode if r[returns] is not None]
        rows.append(_rate_row("return_by_assist_mode", mode, sum(seen), len(seen), floor))
    return {(r["view"], r["category"]): r for r in rows}


def expected_returns(window: list[Row], fw: Row, floor: int) -> Row:
    rank = {s: i for i, s in enumerate(dict.fromkeys([fw["start_state"], *fw["states"], fw["next_action_state"]]))}
    by_user: dict[str, list[Row]] = defaultdict(list)
    for r in sorted(window, key=lambda r: (r["user_id"], r["session_start"], r["session_id"])):
        if r["journey_type"] is not None:
            by_user[r["user_id"]].append(r)
    eligible = [v for v in by_user.values() if len(v) > 1 and not v[0]["reached_next_action"]]
    further = sum(max(rank[r["consumer_state"]] for r in v[1:]) > rank[v[0]["consumer_state"]] for v in eligible)
    row = _rate_row("", "", further, len(eligible), floor)
    return {"users": len(eligible), "users_further": further, "share": row["share"], "ci_low": row["ci_low"],
            "ci_high": row["ci_high"], "low_confidence": row["low_confidence"]}  # fmt: skip


def _return_column(config: Row) -> str:
    goals: list[Row] = config.get("goals") or []
    goal = next((g for g in goals if g["type"] == "return"), None)
    return f"returned__{goal['name']}" if goal else "returned_30d"


def verify_framework(run_dir: str | Path) -> tuple[bool, list[str]]:
    run_dir = Path(run_dir)
    info = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    config: Row = info["config"]
    fw: Row | None = config.get("framework")
    if fw is None:
        return True, ["sin bloque framework: nada que verificar", "RESULT: 0 DIFFERENCES"]
    tables = run_dir / "tables"
    steps: dict[Key, list[tuple[int, str, float | None]]] = defaultdict(list)
    for r in _rows(tables, "runs"):
        steps[(r["user_id"], r["session_id"])].append((r["run_idx"], r["state"], r["dwell_run"]))
    sessions = _rows(tables, "sessions")
    actual = {(s["user_id"], s["session_id"]): s for s in sessions}
    expected: dict[Key, Row] = {}
    for key in actual:
        row = expected_session(sorted(steps[key]), fw)
        expected[key] = row if row is not None else dict.fromkeys(COLUMNS)
    problems = diff_table("sessions", expected, actual, list(COLUMNS))
    keys = window_keys(sessions, datetime.fromisoformat(info["data_end"]), info["window_days"])
    window = [{**actual[k], **expected[k]} for k in sorted(keys)]
    floor = config["thresholds"]["min_segment_sessions"]
    got = {(r["view"], r["category"]): r for r in _rows(tables, "framework_summary") if r["segment"] == ALL}
    problems += diff_table("framework_summary", expected_summary(window, fw, _return_column(config), floor), got,
                           ["sessions", "base_sessions", "share", "ci_low", "ci_high", "low_confidence"])  # fmt: skip
    returns = next(r for r in _rows(tables, "framework_returns") if r["segment"] == ALL)
    want = expected_returns(window, fw, floor)
    problems += [f"framework_returns.{c}: esperado={v!r} motor={returns[c]!r}" for c, v in want.items()
                 if not same(v, returns[c])]  # fmt: skip
    inside = sum(r["journey_type"] is not None for r in expected.values())
    differ = [p for p in problems if not p.startswith(" ")]  # sin las líneas de ejemplo
    report = [f"sesiones: {len(actual)} · en el marco: {inside} "
              f"· ventana: {len(window)}", *[f"  {p}" for p in problems[: 4 * EXAMPLES]]]  # fmt: skip
    report.append(f"RESULT: {len(differ)} DIFFERENCES")
    return not differ, report
