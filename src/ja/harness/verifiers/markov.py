"""Verificador independiente de la cadena de Markov (spec 08 §4.3).

Segunda implementación, en Python puro y sin código de `ja.friction`: reconstruye las transiciones de `ALL` desde `runs`
y la config de `run.json`, y calcula la absorción por **eliminación directa de estados**. Quitar un estado k reparte lo
que pasaba por él: p(i, j) += p(i, k) · p(k, j) / (1 − p(k, k)), y lo mismo con los pasos. Al quitar todos menos uno, lo
que queda es su probabilidad de terminar en cada absorbente. No usa la matriz fundamental ni resuelve un sistema.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

from ja.harness.verifiers.friction import ALL, EXAMPLES, TOL, window_keys

Row = dict[str, Any]
START, EXIT_SITE = "Start", "Exit site"
# Los terminales llevan un prefijo para no confundirse con una página del mismo nombre
Weights = dict[str, dict[str, float]]
END = "end:"


def terminal_labels(config: Row) -> dict[str, str]:
    """Nodo → etiqueta: la meta primaria `reaches_node` y los `other_terminals` (spec 02 §3)."""
    labels: dict[str, str] = {}
    goals: list[Row] = config.get("goals") or []
    for goal in goals:
        if goal.get("primary") and goal["type"] == "reaches_node":
            labels.update(dict.fromkeys(goal["nodes"], goal["label"]))
    others: dict[str, list[str]] = config.get("other_terminals") or {}
    for label, nodes in others.items():
        labels.update(dict.fromkeys(nodes, label))
    return labels


def transitions(paths: Iterable[list[str]], terminals: dict[str, str]) -> Weights:
    """Probabilidades de salida de cada estado, con cada ruta cortada en su primer terminal."""
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    for path in paths:
        here = START
        for page in path:
            if page in terminals:
                counts[here][END + terminals[page]] += 1
                break
            counts[here][page] += 1
            here = page
        else:
            counts[here][END + EXIT_SITE] += 1
    return {s: {t: n / sum(c.values()) for t, n in c.items()} for s, c in counts.items()}


def absorb(weights: Weights, state: str) -> tuple[dict[str, float], float]:
    """(probabilidad de cada terminal, pasos esperados) desde `state`, eliminando los demás estados uno por uno."""
    out = {s: dict(w) for s, w in weights.items()}
    steps = {s: 0.0 if s == START else 1.0 for s in weights}
    for gone in sorted(set(weights) - {state}):
        leaving = out.pop(gone)
        stay = 1.0 - leaving.pop(gone, 0.0)
        for s, row in out.items():
            through = row.pop(gone, 0.0) / stay
            if through:
                steps[s] += through * steps[gone]
                for target, p in leaving.items():
                    row[target] = row.get(target, 0.0) + through * p
    row = out[state]
    stay = 1.0 - row.pop(state, 0.0)
    return {t.removeprefix(END): p / stay for t, p in row.items()}, steps[state] / stay


def compare_absorption(weights: Weights, labels: list[str], actual: list[Row]) -> list[str]:
    """Diferencias contra las filas de `markov_absorption` en `ALL`."""
    got = {(r["state"], r["terminal"]): (r["prob"], r["expected_steps"]) for r in actual}
    want: dict[tuple[str, str], tuple[float, float]] = {}
    for state in weights:
        probs, steps = absorb(weights, state)
        want.update({(state, label): (probs.get(label, 0.0), steps) for label in labels})
    problems: list[str] = []
    missing, extra = sorted(set(want) - set(got)), sorted(set(got) - set(want))
    if missing or extra:
        problems.append(f"filas (estado, terminal): faltan {missing[:EXAMPLES]}, sobran {extra[:EXAMPLES]}")
    for key in sorted(set(want) & set(got)):
        for column, a, b in zip(("prob", "expected_steps"), want[key], got[key], strict=True):
            if b is None or not abs(a - b) <= TOL:
                problems.append(f"{key[0]} → {key[1]}.{column}: esperado={a!r} markov={b!r}")
    return problems


def _rows(tables: Path, name: str) -> list[Row]:
    import polars as pl

    return pl.read_parquet(tables / f"{name}.parquet").to_dicts()


def verify_markov(run_dir: str | Path) -> tuple[bool, list[str]]:
    run_dir = Path(run_dir)
    info = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    tables = run_dir / "tables"
    keys = window_keys(_rows(tables, "sessions"), datetime.fromisoformat(info["data_end"]), info["window_days"])
    paths: dict[tuple[str, str], list[str]] = defaultdict(list)
    for run in sorted(_rows(tables, "runs"), key=lambda r: r["run_idx"]):
        key = (run["user_id"], run["session_id"])
        if key in keys:
            paths[key].append(run["state"])
    terminals = terminal_labels(info["config"])
    weights = transitions(paths.values(), terminals)
    actual = [r for r in _rows(tables, "markov_absorption") if r["segment"] == ALL]
    problems = compare_absorption(weights, [*dict.fromkeys(terminals.values()), EXIT_SITE], actual)
    report = [f"ventana: {len(paths)} sesiones · estados transitorios: {len(weights)}"]
    report += [f"  {p}" for p in problems[: 4 * EXAMPLES]]
    report.append(f"RESULT: {len(problems)} DIFFERENCES")
    return not problems, report
