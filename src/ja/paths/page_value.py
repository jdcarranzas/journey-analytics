"""Valor de navegación (`page_value`, spec 05 §3): cuántos pasos por sesión se perderían sin cada página.

Para todos los journeys, sobre la cadena de Friction (JA-25). Quitar una página manda a `Exit site` a quien iba a ella,
como en `attribution`: se pierde la probabilidad de pasar por ella por los pasos que se esperan desde ella.

- `depth_loss_steps`: pasos por sesión que se pierden; `depth_loss_share` = eso / `expected_steps_from_start`.
- `value_share`: `depth_loss_steps` repartido entre las páginas de contenido (nulo en las demás).
- `expected_steps_from_start` = el promedio observado; la cadena se valida antes (1e-9) y, si no, la corrida falla.
"""

from __future__ import annotations

import polars as pl

from ja.paths.attribution import Pages
from ja.paths.chain import DECIMALS, Flows, Solution, removal

PAGE_VALUE_COLUMNS = ["state", "depth_loss_steps", "depth_loss_share", "value_share", "expected_steps_from_start"]


def page_value(flows: Flows, solution: Solution, pages: Pages) -> pl.DataFrame:
    expected = float(solution.steps[0])
    lost = removal(solution, -1)[1:]
    frame = pages.frame.with_columns(
        pl.Series("depth_loss_steps", lost, dtype=pl.Float64),
        pl.Series("depth_loss_share", lost / expected, dtype=pl.Float64),
        pages.share(lost, only_content=True).alias("value_share"),
        pl.lit(expected).alias("expected_steps_from_start"),
    )
    return frame.select(PAGE_VALUE_COLUMNS).with_columns(pl.exclude("state").round(DECIMALS))
