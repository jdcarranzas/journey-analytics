"""Verificador independiente de la fricción (spec 08 §4.2).

Segunda implementación, en Python puro y sin código de `ja.friction`: lee `runs`, `sessions`, `step_metrics` y la
config efectiva de `run.json`, rehace la ventana y, desde las **rutas** de cada sesión (no desde `is_revisit` /
`is_pingpong`), recalcula por página en `ALL`: llegadas, los tres resultados (`friction_score` = vuelve a algo visto,
`exit_after_arrival_rate`, `forward_rate`), los componentes del backtrack, `quick_bounce_rate`, la referencia de
contenido (`base_friction`) y `friction_tier` (Wilson 95 %).
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

Row = dict[str, Any]
Key = tuple[str, str]
ALL = "ALL"
QUICK_SECS = 10
TOL = 1e-9
EXAMPLES = 5
RATES = ("friction_score", "bounce_back_rate", "other_backtrack_rate", "exit_after_arrival_rate", "forward_rate",
         "quick_bounce_rate", "base_friction")  # fmt: skip


def structural_nodes(config: Row) -> set[str]:
    """Spec 02 §3: nodos de metas `reaches_node`, de embudos y de `other_terminals`."""
    nodes: set[str] = set()
    goals: list[Row] = config.get("goals") or []
    for goal in goals:
        if goal["type"] == "reaches_node":
            for field in ("nodes", "attempt_nodes", "funnel_nodes"):
                found: list[str] = goal.get(field) or []
                nodes.update(found)
    funnels: list[Row] = config.get("funnels") or []
    for funnel in funnels:
        nodes.update(str(funnel[k]) for k in ("entry", "complete", "interrupt") if funnel.get(k))
    terminals: dict[str, list[str]] = config.get("other_terminals") or {}
    for terminal in terminals.values():
        nodes.update(terminal)
    return nodes


def window_keys(sessions: list[Row], data_end: datetime, window_days: int | None) -> set[Key]:
    if window_days is None:
        return {(s["user_id"], s["session_id"]) for s in sessions}
    start = datetime.combine(data_end.date() - timedelta(days=window_days - 1), datetime.min.time())
    return {(s["user_id"], s["session_id"]) for s in sessions if s["session_start"] >= start}


def _wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, center - half), min(1.0, center + half)


def expected_pages(paths: dict[Key, list[tuple[str, datetime]]], structural: set[str]) -> dict[str, Row]:
    counts: dict[str, Row] = defaultdict(lambda: {"n": 0, "back": 0, "bounce": 0, "exit": 0, "quick": 0})
    for path in paths.values():
        for i in range(1, len(path)):
            state, ts = path[i]
            c = counts[state]
            c["n"] += 1
            if i + 1 == len(path):
                c["exit"] += 1
                continue
            nxt, nxt_ts = path[i + 1]
            bounce = nxt == path[i - 1][0]
            c["back"] += nxt in {s for s, _ in path[: i + 1]}
            c["bounce"] += bounce
            c["quick"] += bounce and (nxt_ts - ts).total_seconds() < QUICK_SECS
    content = [c for s, c in counts.items() if s not in structural]
    n_base = sum(c["n"] for c in content)
    base = sum(c["back"] for c in content) / n_base if n_base else None
    out: dict[str, Row] = {}
    for state, c in counts.items():
        n = c["n"]
        lo, hi = _wilson(c["back"], n)
        tier = "typical" if base is None else "above" if lo > base else "below" if hi < base else "typical"
        out[state] = {
            "arrivals": n, "friction_score": c["back"] / n, "bounce_back_rate": c["bounce"] / n,
            "other_backtrack_rate": (c["back"] - c["bounce"]) / n, "exit_after_arrival_rate": c["exit"] / n,
            "forward_rate": (n - c["back"] - c["exit"]) / n, "quick_bounce_rate": c["quick"] / n,
            "base_friction": base, "friction_tier": tier,
        }  # fmt: skip
    return out


def compare_pages(expected: dict[str, Row], actual: dict[str, Row]) -> list[str]:
    problems: list[str] = []
    missing = sorted(set(expected) - set(actual))
    extra = sorted(set(actual) - set(expected))
    if missing or extra:
        problems.append(f"páginas con llegadas: faltan {missing[:EXAMPLES]}, sobran {extra[:EXAMPLES]}")
    for state in sorted(set(expected) & set(actual)):
        want, got = expected[state], actual[state]
        for column in ("arrivals", "friction_tier", *RATES):
            a, b = want[column], got[column]
            same = a == b if isinstance(a, int | str) or a is None or b is None else abs(a - b) <= TOL
            if not same:
                problems.append(f"{state}.{column}: esperado={a!r} friction={b!r}")
    return problems


def _rows(tables: Path, name: str) -> list[Row]:
    import polars as pl

    return pl.read_parquet(tables / f"{name}.parquet").to_dicts()


def verify_friction(run_dir: str | Path) -> tuple[bool, list[str]]:
    run_dir = Path(run_dir)
    info = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    tables = run_dir / "tables"
    data_end = datetime.fromisoformat(info["data_end"])
    keys = window_keys(_rows(tables, "sessions"), data_end, info["window_days"])
    report = [f"ventana: {len(keys)} sesiones (run.json: {info['window_sessions']})"]
    problems = [] if len(keys) == info["window_sessions"] else ["la ventana no coincide con run.json"]
    by_session: dict[Key, list[Row]] = defaultdict(list)
    for run in _rows(tables, "runs"):
        key = (run["user_id"], run["session_id"])
        if key in keys:
            by_session[key].append(run)
    paths = {
        k: [(r["state"], r["run_start_ts"]) for r in sorted(rs, key=lambda r: r["run_idx"])]
        for k, rs in by_session.items()
    }
    expected = expected_pages(paths, structural_nodes(info["config"]))
    actual = {r["state"]: r for r in _rows(tables, "step_metrics") if r["segment"] == ALL and r["arrivals"] is not None}
    problems += compare_pages(expected, actual)
    report += [f"  {p}" for p in problems[: 4 * EXAMPLES]]
    report.append(f"páginas comparadas: {len(expected)}")
    report.append(f"RESULT: {len(problems)} DIFFERENCES")
    return not problems, report
