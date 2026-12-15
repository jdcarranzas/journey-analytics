"""Verificador independiente de Paths (spec 08 §4.4).

Segunda implementación, en Python puro y sin código de `ja.paths`: lee `runs`, `sessions`, `path_summary`, `attribution`
y la config efectiva de `run.json`, y recalcula en `ALL`:

- por meta (la primaria y cada `return`): la clave de ruta de cada sesión (descubrimiento sin `key_exclude`, agrupación,
  colapso y corte), y por ruta `route_steps`, `sessions`, `users`, `goal_sessions`, `goal_rate`, `base_rate` y
  `efficiency_tier`, con su propio Wilson;
- de la meta primaria, el `removal_effect` de cada página: **quita la página de verdad** (lo que iba a ella va a
  `Exit site`) y vuelve a absorber por eliminación de estados (`ja.harness.verifiers.markov`).
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from ja.harness.verifiers.friction import ALL, EXAMPLES, TOL, _wilson, window_keys  # pyright: ignore[reportPrivateUsage]
from ja.harness.verifiers.markov import END, EXIT_SITE, START, Weights, absorb, terminal_labels, transitions

Row = dict[str, Any]
Key = tuple[str, str]
SEPARATOR, MORE = " › ", "…"
FUNNEL_ONLY = "(funnel only — no discovery)"
COUNTS = ("route_steps", "sessions", "users", "goal_sessions")
RATES = ("goal_rate", "base_rate")


def route_key(path: list[str], goal_nodes: set[str], exclude: set[str], grouping: Row) -> tuple[str, int]:
    """(`path_key`, `route_steps`) de una sesión (spec 05 §1)."""
    if goal_nodes & set(path):
        path = path[: min(i for i, p in enumerate(path) if p in goal_nodes)]
    mapping: dict[str, str] = grouping.get("map") or {}
    other = grouping.get("unmapped_label")
    labels: list[str] = []
    for page in path:
        if page in exclude:
            continue
        label = mapping.get(page, page if other is None else other)
        if not labels or labels[-1] != label:
            labels.append(label)
    if not labels:
        return FUNNEL_ONLY, 0
    limit: int = grouping.get("max_steps", 6)
    if len(labels) > limit:
        return SEPARATOR.join([*labels[:limit], MORE]), limit + 1
    return SEPARATOR.join(labels), len(labels)


def goal_specs(config: Row) -> list[tuple[str, set[str], set[str]]]:
    """(meta, nodos de meta, nodos excluidos de la clave) de la primaria y de cada `return` (spec 02 §3)."""
    others: dict[str, list[str]] = config.get("other_terminals") or {}
    terminals = {n for nodes in others.values() for n in nodes}
    goals: list[Row] = config.get("goals") or []
    out: list[tuple[str, set[str], set[str]]] = []
    for goal in goals:
        if goal["type"] == "return":
            out.append((goal["name"], set(), set()))
        elif goal.get("primary"):
            nodes: list[str] = goal["nodes"]
            own: set[str] = {*nodes, *(goal.get("attempt_nodes") or []), *(goal.get("funnel_nodes") or [])}
            out.append((goal["name"], set(nodes), own | terminals | {EXIT_SITE}))
    return out


def expected_summary(paths: dict[Key, list[str]], sessions: dict[Key, Row], config: Row) -> dict[tuple[str, str], Row]:
    """Filas (meta, ruta) de `path_summary` en `ALL`, solo con lo que recalcula el verificador."""
    rows: dict[tuple[str, str], Row] = {}
    for goal, nodes, exclude in goal_specs(config):
        column = f"returned__{goal}" if not nodes else None
        routes: dict[str, list[tuple[str, bool, int]]] = defaultdict(list)
        for key, path in paths.items():
            reached = bool(nodes & set(path)) if column is None else sessions[key][column]
            if reached is None:
                continue  # censurada
            path_key, steps = route_key(path, nodes, exclude, config.get("path_grouping") or {})
            routes[path_key].append((key[0], bool(reached), steps))
        ranked = [s for k, v in routes.items() if k != FUNNEL_ONLY for s in v]
        base = sum(r for _, r, _ in ranked) / len(ranked) if ranked else None
        for path_key, members in routes.items():
            wins = sum(r for _, r, _ in members)
            low, high = _wilson(wins, len(members))
            tier = None
            if path_key != FUNNEL_ONLY and base is not None:
                tier = "better" if low > base + TOL else "worse" if high < base - TOL else "similar"
            rows[(goal, path_key)] = {
                "route_steps": members[0][2], "sessions": len(members), "users": len({u for u, _, _ in members}),
                "goal_sessions": wins, "goal_rate": wins / len(members), "base_rate": base, "efficiency_tier": tier,
            }  # fmt: skip
    return rows


def without(weights: Weights, page: str) -> Weights:
    """La cadena sin `page`: lo que iba a ella va a `Exit site`."""
    out: Weights = {}
    for state, row in weights.items():
        if state == page:
            continue
        moved = dict(row)
        gone = moved.pop(page, 0.0)
        if gone:
            moved[END + EXIT_SITE] = moved.get(END + EXIT_SITE, 0.0) + gone
        out[state] = moved
    return out


def expected_removal(paths: list[list[str]], config: Row) -> dict[str, float]:
    """`removal_effect` de la meta primaria por página, quitando cada página y volviendo a absorber."""
    terminals = terminal_labels(config)
    goals: list[Row] = config.get("goals") or []
    goal = next((g["label"] for g in goals if g.get("primary") and g["type"] == "reaches_node"), None)
    if goal is None:
        return {}
    weights = transitions(paths, terminals)
    p_start = absorb(weights, START)[0].get(goal, 0.0)
    effects: dict[str, float] = {}
    for page in sorted(set(weights) - {START}):
        p_without = absorb(without(weights, page), START)[0].get(goal, 0.0)
        effects[page] = 1 - p_without / p_start if p_start > 0 else 0.0
    return effects


def _rows(tables: Path, name: str) -> list[Row]:
    import polars as pl

    path = tables / f"{name}.parquet"
    return pl.read_parquet(path).to_dicts() if path.is_file() else []


def _compare(name: str, want: dict[Any, Row], got: dict[Any, Row]) -> list[str]:
    problems: list[str] = []
    missing, extra = sorted(set(want) - set(got)), sorted(set(got) - set(want))
    if missing or extra:
        problems.append(f"{name}: filas faltan {missing[:EXAMPLES]}, sobran {extra[:EXAMPLES]}")
    for key in sorted(set(want) & set(got)):
        for column, a in want[key].items():
            b = got[key][column]
            exact = column in COUNTS or column == "efficiency_tier"
            ok = a == b if exact or a is None or b is None else abs(a - b) <= TOL
            if not ok:
                problems.append(f"{name} {key}.{column}: esperado={a!r} paths={b!r}")
    return problems


def verify_paths(run_dir: str | Path) -> tuple[bool, list[str]]:
    run_dir = Path(run_dir)
    info = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    tables, config = run_dir / "tables", info["config"]
    session_rows = _rows(tables, "sessions")
    keys = window_keys(session_rows, datetime.fromisoformat(info["data_end"]), info["window_days"])
    sessions = {(s["user_id"], s["session_id"]): s for s in session_rows if (s["user_id"], s["session_id"]) in keys}
    paths: dict[Key, list[str]] = defaultdict(list)
    for run in sorted(_rows(tables, "runs"), key=lambda r: r["run_idx"]):
        key = (run["user_id"], run["session_id"])
        if key in keys:
            paths[key].append(run["state"])
    want = expected_summary(paths, sessions, config)
    got = {(r["goal"], r["path_key"]): r for r in _rows(tables, "path_summary") if r["segment"] == ALL}
    problems = _compare("path_summary", want, got)
    effects = expected_removal(list(paths.values()), config)
    primary = next((g for g, nodes, _ in goal_specs(config) if nodes), None)
    credit = {r["state"]: r for r in _rows(tables, "attribution") if r["segment"] == ALL and r["goal"] == primary}
    problems += _compare("attribution", {s: {"removal_effect": e} for s, e in effects.items()}, credit)
    goals = Counter(g for g, _ in want)
    report = [f"ventana: {len(paths)} sesiones · rutas por meta: {dict(goals)} · páginas con crédito: {len(effects)}"]
    report += [f"  {p}" for p in problems[: 4 * EXAMPLES]]
    report.append(f"RESULT: {len(problems)} DIFFERENCES")
    return not problems, report
