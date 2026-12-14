"""Cadena de Markov con memoria (spec 04 §7): el estado es (página previa, página).

Un par con menos de `min_path_visits` visitas usa (*, página), el **backoff**: las transiciones de **todas** las visitas
a la página, vengan de donde vengan. Mismo corte y mismos absorbentes que la de primer orden (`ja.friction.markov`).

Con todos los pares en `backoff` es la cadena de primer orden; con todos los pares completos, `p_goal(Start)` es la tasa
observada. En el medio no lo es exactamente: las visitas de un par chico cuentan en el backoff con las
de los demás pares.
"""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from ja.config import EXIT_SITE, START
from ja.friction.markov import DECIMALS, SESSION_KEY, Terminals, solve

ANY = "*"
PAIR_COLUMNS = ["prev_state", "state", "level", "pair_visits", "p_goal", "expected_steps"]
State = tuple[str, str]


@dataclass(frozen=True)
class PathModel:
    pairs: pl.DataFrame  # `markov_path_states`: una fila por par observado, con el valor que le toca
    pages: pl.DataFrame  # `state, p_goal, expected_steps` del backoff de cada página
    start_p_goal: float | None


def fit_path_model(steps: pl.DataFrame, terminals: Terminals, min_visits: int) -> PathModel:
    """Ajusta la cadena con los pasos de `chain_steps`."""
    pages = steps.filter(pl.col("terminal").is_null())
    visits = pages.group_by("prev_run_state", "state").len().sort("prev_run_state", "state")
    kept = {(p, s) for p, s, n in visits.iter_rows() if n >= min_visits}
    states: list[State] = [(ANY, START), *sorted(kept), *((ANY, s) for s in sorted(visits["state"].unique()))]

    def state_of(prev: str, page: str) -> State:
        return (prev, page) if (prev, page) in kept else (ANY, page)

    moves: list[tuple[State, State, int]] = []
    ends: list[tuple[State, str, int]] = []
    for prev, page, nxt, terminal, n in _transitions(steps).iter_rows():
        # la visita cuenta en su par (si alcanza) y siempre en el backoff de la página
        for src in {state_of(prev, page), (ANY, page)}:
            if terminal is None:
                moves.append((src, state_of(page, nxt), n))
            else:
                ends.append((src, terminal, n))
    probs, expected = solve(states, moves, ends, terminals.labels)
    goal = None if terminals.goal is None else terminals.labels.index(terminals.goal)
    value = {s: (None if goal is None else float(probs[i, goal]), float(expected[i])) for i, s in enumerate(states)}
    rows = [
        (p, s, "pair" if (p, s) in kept else "backoff", n, *value[state_of(p, s)]) for p, s, n in visits.iter_rows()
    ]
    schema = {"prev_state": pl.String, "state": pl.String, "level": pl.String, "pair_visits": pl.Int64,
              "p_goal": pl.Float64, "expected_steps": pl.Float64}  # fmt: skip
    rounded = pl.col("p_goal", "expected_steps").round(DECIMALS)
    by_page = [(s, *value[(p, s)]) for p, s in states[1:] if p == ANY]
    page_schema = {"state": pl.String, "p_goal": pl.Float64, "expected_steps": pl.Float64}
    return PathModel(
        pl.DataFrame(rows, schema=schema, orient="row").with_columns(rounded),
        pl.DataFrame(by_page, schema=page_schema, orient="row").with_columns(rounded),
        value[(ANY, START)][0],
    )


def _transitions(steps: pl.DataFrame) -> pl.DataFrame:
    """Conteo por (previa, página, siguiente, terminal): `terminal` nulo si sigue en una página transitoria."""
    ordered = steps.sort([*SESSION_KEY, "run_idx"])
    nxt = ordered.with_columns(
        pl.col("state").shift(-1).over(SESSION_KEY).alias("next"),
        pl.col("terminal").shift(-1).over(SESSION_KEY).alias("_next_terminal"),
    ).filter(pl.col("terminal").is_null())
    end = pl.when(pl.col("next").is_null()).then(pl.lit(EXIT_SITE)).otherwise(pl.col("_next_terminal"))
    visits = nxt.select(pl.col("prev_run_state").alias("prev"), "state", "next", end.alias("terminal"))
    entries = ordered.filter(pl.col("run_idx") == 1).select(
        pl.lit(ANY).alias("prev"), pl.lit(START).alias("state"), pl.col("state").alias("next"), "terminal"
    )
    keys = ["prev", "state", "next", "terminal"]
    return pl.concat([entries, visits]).group_by(keys).len().sort(keys)
