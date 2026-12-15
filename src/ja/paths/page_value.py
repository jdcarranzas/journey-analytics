"""Valor de navegación (`page_value`, spec 05 §3): cuántos pasos por sesión se perderían sin cada página.

Para todos los journeys, sobre la cadena de Friction (JA-25). Quitar una página manda a `Exit site` a quien iba a ella,
como en `attribution`: se pierde la probabilidad de pasar por ella por los pasos que se esperan desde ella.

- `depth_loss_steps`: pasos por sesión que se pierden; `depth_loss_share` = eso / `expected_steps_from_start`, con su
  intervalo por bootstrap de usuario (`dl_low`, `dl_high`) en los grupos con ≥ `min_bootstrap_sessions` sesiones.
- `value_share`: `depth_loss_steps` repartido entre las páginas de contenido (nulo en las demás).
- `expected_steps_from_start` = el promedio observado; la cadena se valida antes (1e-9) y, si no, la corrida falla.
"""

from __future__ import annotations

import polars as pl

from ja.paths.attribution import Pages
from ja.paths.bootstrap import Bootstrap
from ja.paths.chain import DECIMALS, FloatArray, Flows, Solution, removal

PAGE_VALUE_COLUMNS = [
    "state", "depth_loss_steps", "depth_loss_share", "dl_low", "dl_high", "value_share", "expected_steps_from_start",
]  # fmt: skip


def depth_loss_share(solution: Solution) -> FloatArray:
    return removal(solution, -1)[1:] / float(solution.steps[0])


def page_value(flows: Flows, solution: Solution, pages: Pages, boot: Bootstrap | None = None) -> pl.DataFrame:
    """Sin `boot`, el intervalo de `depth_loss_share` (`dl_low`, `dl_high`) queda nulo."""
    expected = float(solution.steps[0])
    lost = removal(solution, -1)[1:]
    nulls = [None] * len(lost)
    low, high = (nulls, nulls) if boot is None else boot.intervals(flows, depth_loss_share)
    frame = pages.frame.with_columns(
        pl.Series("depth_loss_steps", lost, dtype=pl.Float64),
        pl.Series("depth_loss_share", lost / expected, dtype=pl.Float64),
        pl.Series("dl_low", low, dtype=pl.Float64),
        pl.Series("dl_high", high, dtype=pl.Float64),
        pages.share(lost, only_content=True).alias("value_share"),
        pl.lit(expected).alias("expected_steps_from_start"),
    )
    return frame.select(PAGE_VALUE_COLUMNS).with_columns(pl.exclude("state").round(DECIMALS))
