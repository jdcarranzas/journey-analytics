"""La cadena de Markov de cada meta, con la que Paths calcula el crédito y el valor de las páginas (spec 05 §2, §3).

- Meta primaria: la de Friction (JA-25), con cada sesión cortada en su primer absorbente.
- Meta `return` (D2 de la tanda 05): la sesión completa, sin corte en los terminales; el último paso va a `Returned`
  si la sesión volvió y a `Exit site` si no.
- Sin metas (`page_value`): la de Friction, sin meta.

`Flows` guarda cada transición con su usuario, para resolver la cadena con todas las sesiones o con una réplica de
bootstrap (pesos por usuario). Quitar una página manda a `Exit site` a quien iba a ella: con la matriz fundamental, eso
resta de `Start` la probabilidad de pasar por la página por lo que se espera desde ella (`N[Start, X] / N[X, X]`).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import polars as pl
from numpy.typing import NDArray

from ja.config import EXIT_SITE, START
from ja.friction.markov import SESSION_KEY, Chain, Terminals, check_chain, pages_that_exit
from ja.stats import with_fundamental

RETURNED = "Returned"
DECIMALS = 10
FloatArray = NDArray[np.float64]


def return_steps(runs: pl.DataFrame, reached: pl.DataFrame) -> pl.DataFrame:
    """Pasos de `chain_steps` para una meta `return`: `reached` trae las llaves de las sesiones que volvieron."""
    steps = runs.select(*SESSION_KEY, "run_idx", "prev_run_state", "state", pl.lit(None, pl.String).alias("terminal"))
    last = steps.filter(pl.col("run_idx") == pl.col("run_idx").max().over(SESSION_KEY))
    back = last.join(reached, on=SESSION_KEY, how="semi").select(
        *SESSION_KEY,
        pl.col("run_idx") + 1,
        pl.col("state").alias("prev_run_state"),
        pl.lit(RETURNED).alias("state"),
        pl.lit(RETURNED).alias("terminal"),
    )
    return pl.concat([steps, back]).sort([*SESSION_KEY, "run_idx"])


RETURN_TERMINALS = Terminals({RETURNED: RETURNED}, RETURNED)


@dataclass(frozen=True)
class Solution:
    fundamental: FloatArray  # N, estado × estado
    probs: FloatArray  # estado × `terminals.labels`
    steps: FloatArray  # pasos esperados por estado

    def through(self) -> FloatArray:
        """Probabilidad de pasar por cada estado saliendo de `Start`."""
        n = self.fundamental
        return n[0] / np.diag(n)


@dataclass(frozen=True)
class Flows:
    states: list[str]  # `Start` y las páginas transitorias, ordenadas
    terminals: Terminals
    users: NDArray[np.int64]  # usuario de cada transición (índice en 0..n_users)
    cells: NDArray[np.int64]  # origen · (estados + absorbentes) + destino
    n_users: int

    @classmethod
    def from_steps(cls, steps: pl.DataFrame, terminals: Terminals) -> Flows:
        pages = steps.filter(pl.col("terminal").is_null())
        states = [START, *sorted(pages["state"].unique().to_list())]
        index = {s: i for i, s in enumerate(states)} | {
            t: len(states) + i for i, t in enumerate(terminals.labels)
        }  # fmt: skip
        moves = steps.select("user_id", "prev_run_state", pl.coalesce("terminal", "state").alias("to")).vstack(
            _last_exits(steps)
        )
        users = (moves["user_id"].rank("dense") - 1).cast(pl.Int64).to_numpy()  # por nombre: estable entre corridas
        src = moves["prev_run_state"].replace_strict(index, return_dtype=pl.Int64).to_numpy()
        dst = moves["to"].replace_strict(index, return_dtype=pl.Int64).to_numpy()
        width = len(states) + len(terminals.labels)
        return cls(states, terminals, users, src * width + dst, int(users.max()) + 1 if len(users) else 0)

    def solve(self, user_weights: NDArray[np.int64] | None = None) -> Solution:
        n, width = len(self.states), len(self.states) + len(self.terminals.labels)
        weights = None if user_weights is None else user_weights[self.users]
        counts = np.bincount(self.cells, weights=weights, minlength=n * width).reshape(n, width)
        counts = np.rint(counts).astype(np.int64)
        fundamental, probs, steps = with_fundamental(counts[:, :n], counts[:, n:], (np.arange(n) > 0).astype(float))
        return Solution(fundamental, probs, steps)

    def checked(self, steps: pl.DataFrame, group: str) -> Solution:
        """La solución con todas las sesiones, validada contra lo observado (falla la corrida si no lo reproduce)."""
        solution = self.solve()
        check_chain(Chain(self.states, self.terminals, solution.probs, solution.steps), steps, group)
        return solution

    @property
    def goal_column(self) -> int | None:
        goal = self.terminals.goal
        return None if goal is None else self.terminals.labels.index(goal)


def _last_exits(steps: pl.DataFrame) -> pl.DataFrame:
    """Una transición a `Exit site` desde el último paso de cada sesión sin terminal."""
    exits = pages_that_exit(steps).filter(pl.col("run_idx") == pl.col("run_idx").max().over(SESSION_KEY))
    return exits.select("user_id", pl.col("state").alias("prev_run_state"), pl.lit(EXIT_SITE).alias("to"))


def removal(solution: Solution, column: int) -> FloatArray:
    """Lo que `Start` pierde de `probs[:, column]` (o de los pasos, con `column` = -1) al quitar cada estado."""
    values = solution.steps if column < 0 else solution.probs[:, column]
    lost = solution.through() * values
    lost[0] = 0.0  # `Start` no se quita
    return lost
