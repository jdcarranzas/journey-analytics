"""Cadena de Markov absorbente de primer orden (spec 04 §7), sobre los pasos (`runs`) de un grupo.

- Transitorios: `Start` + cada página. Absorbentes: la meta primaria (si hay), cada terminal de `other_terminals` y
  `Exit site`.
- Cada sesión se corta en su **primer** absorbente (D1 de la tanda 04): lo que pasa después no entra en la cadena. Sin
  terminal, el último paso va a `Exit site`.
- `expected_steps` = visitas a páginas transitorias hasta terminar, incluida la actual. La visita al terminal no cuenta
  (es el final) y `Start` tampoco (no es un paso).
- `check_chain`: `p_goal(Start)` y los pasos desde `Start` deben dar lo observado (1e-9, sin redondear).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import polars as pl
from numpy.typing import NDArray

from ja.config import EXIT_SITE, START, Journey
from ja.stats import absorption

SESSION_KEY = ["user_id", "session_id"]
DECIMALS = 10
TOL = 1e-9
ABSORPTION_COLUMNS = ["state", "terminal", "prob", "expected_steps"]
PAGE_COLUMNS = ["state", "p_goal", "p_other_terminal", "p_exit", "expected_steps", "expected_remaining_steps"]


class MarkovCheckError(RuntimeError):
    """La cadena no reproduce lo observado: la corrida falla."""


@dataclass(frozen=True)
class Terminals:
    """Nodos absorbentes: nodo → etiqueta del terminal, y qué etiqueta es la meta (None sin meta primaria)."""

    by_node: dict[str, str]
    goal: str | None

    @property
    def labels(self) -> list[str]:
        return [*dict.fromkeys(self.by_node.values()), EXIT_SITE]


def journey_terminals(journey: Journey) -> Terminals:
    """Los absorbentes del journey (spec 02 §3): la meta primaria, si hay, y `other_terminals`."""
    goal = journey.config.primary_goal()
    by_node = {n: label for label, nodes in journey.derived.terminals.items() for n in nodes}
    return Terminals(by_node, goal.label if goal is not None else None)


@dataclass(frozen=True)
class Chain:
    states: list[str]  # `Start` y las páginas transitorias
    terminals: Terminals
    probs: NDArray[np.float64]  # estado × `terminals.labels`
    steps: NDArray[np.float64]  # pasos esperados por estado

    def p_goal(self) -> NDArray[np.float64] | None:
        goal = self.terminals.goal
        return None if goal is None else self.probs[:, self.terminals.labels.index(goal)]


def chain_steps(runs: pl.DataFrame, terminals: Terminals) -> pl.DataFrame:
    """Los pasos hasta el primer absorbente de cada sesión, con `terminal` (nulo en las páginas transitorias)."""
    label = pl.col("state").replace_strict(terminals.by_node, default=None, return_dtype=pl.String)
    steps = runs.select(*SESSION_KEY, "run_idx", "prev_run_state", "state", label.alias("terminal"))
    first = pl.col("run_idx").filter(pl.col("terminal").is_not_null()).min().over(SESSION_KEY)
    return steps.filter(first.is_null() | (pl.col("run_idx") <= first))


def _last(steps: pl.DataFrame) -> pl.DataFrame:
    return steps.filter(pl.col("run_idx") == pl.col("run_idx").max().over(SESSION_KEY))


def fit_chain(steps: pl.DataFrame, terminals: Terminals) -> Chain:
    """Ajusta la cadena con los pasos de `chain_steps`."""
    pages = steps.filter(pl.col("terminal").is_null())
    states = [START, *sorted(pages["state"].unique().to_list())]
    moves = pages.group_by("prev_run_state", "state").len().rows()
    ends = steps.filter(pl.col("terminal").is_not_null()).group_by("prev_run_state", "terminal").len().rows()
    exits = [(src, EXIT_SITE, n) for src, n in _last(pages_that_exit(steps)).group_by("state").len().iter_rows()]
    probs, expected = solve(states, moves, [*ends, *exits], terminals.labels)
    return Chain(states, terminals, probs, expected)


def solve[S](
    states: list[S], moves: list[tuple[S, S, int]], ends: list[tuple[S, str, int]], labels: list[str]
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Absorción desde transiciones contadas. `states[0]` es `Start`, que no cuenta como paso."""
    index = {s: i for i, s in enumerate(states)}
    column = {t: i for i, t in enumerate(labels)}
    transient = np.zeros((len(states), len(states)), dtype=np.int64)
    absorbed = np.zeros((len(states), len(labels)), dtype=np.int64)
    for src, dst, n in moves:
        transient[index[src], index[dst]] += n
    for src, label, n in ends:
        absorbed[index[src], column[label]] += n
    weight = np.ones(len(states))
    weight[0] = 0.0
    return absorption(transient, absorbed, weight)


def pages_that_exit(steps: pl.DataFrame) -> pl.DataFrame:
    """Pasos de las sesiones sin terminal (su último paso va a `Exit site`)."""
    return steps.filter(pl.col("terminal").is_null().all().over(SESSION_KEY))


def observed(steps: pl.DataFrame, terminals: Terminals) -> tuple[float | None, float]:
    """(tasa de sesiones cuyo primer terminal es la meta, promedio de pasos antes del absorbente)."""
    n = steps.select(SESSION_KEY).unique().height
    mean_steps = steps["terminal"].null_count() / n
    if terminals.goal is None:
        return None, mean_steps
    return steps.filter(pl.col("terminal") == terminals.goal).height / n, mean_steps


def check_chain(chain: Chain, steps: pl.DataFrame, group: str) -> None:
    """Falla si la cadena no reproduce la tasa de meta o los pasos observados desde `Start`."""
    rate, mean_steps = observed(steps, chain.terminals)
    p_goal = chain.p_goal()
    pairs = [("pasos esperados(Start)", float(chain.steps[0]), mean_steps)]
    if p_goal is not None and rate is not None:
        pairs.append(("p_goal(Start)", float(p_goal[0]), rate))
    problems = [f"{name} = {got!r}, observado = {want!r}" for name, got, want in pairs if not abs(got - want) <= TOL]
    if problems:
        raise MarkovCheckError(f"la cadena de Markov no reproduce lo observado en {group}: {'; '.join(problems)}")


def markov_absorption(chain: Chain) -> pl.DataFrame:
    rows = [
        (state, terminal, float(chain.probs[i, t]), float(chain.steps[i]))
        for i, state in enumerate(chain.states)
        for t, terminal in enumerate(chain.terminals.labels)
    ]
    schema = {"state": pl.String, "terminal": pl.String, "prob": pl.Float64, "expected_steps": pl.Float64}
    frame = pl.DataFrame(rows, schema=schema, orient="row")
    return frame.with_columns(pl.col("prob", "expected_steps").round(DECIMALS)).sort("state", "terminal")


def page_absorption(chain: Chain) -> pl.DataFrame:
    """Columnas de `step_metrics`: una fila por página, también las absorbentes (sin pasos: ahí termina la cadena)."""
    labels = chain.terminals.labels
    goal = chain.terminals.goal
    others = [i for i, t in enumerate(labels) if t not in (goal, EXIT_SITE)]
    rows: list[tuple[object, ...]] = []
    for i, state in enumerate(chain.states[1:], start=1):
        probs = chain.probs[i]
        p_goal = None if goal is None else float(probs[labels.index(goal)])
        steps = float(chain.steps[i])
        rows.append((state, p_goal, sum(float(probs[j]) for j in others), float(probs[-1]), steps, steps - 1))
    for node, label in sorted(chain.terminals.by_node.items()):
        p_goal = None if goal is None else float(label == goal)
        rows.append((node, p_goal, float(label != goal), 0.0, None, None))
    schema = dict.fromkeys(PAGE_COLUMNS, pl.Float64) | {"state": pl.String}
    frame = pl.DataFrame(rows, schema=schema, orient="row")
    return frame.with_columns(pl.exclude("state").round(DECIMALS)).sort("state")
