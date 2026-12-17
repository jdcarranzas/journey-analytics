"""Tipo de journey de la sesión (spec 06 §3, D4 de la tanda 07).

Gana la primera regla que se cumple:

1. **High-value:** llega a la acción siguiente.
2. **Friction:** `stage_moves_back` ≥ `friction_min_backtracks` sin avanzar (`stage_gain` ≤ 0; nulo cuenta como 0).
3. **Unresolved:** sin lectura significativa (`read_pages` = 0).
4. **Exploratory:** avanza (`stage_gain` > 0) o lee ≥ `explore_min_pages` páginas del marco.
5. **Quick answer:** lee una sola página (si `quick_answer`).

Toda visita del marco tiene un tipo: la que no cumple ninguna (p. ej. una sola lectura con `quick_answer = false`)
queda `Unresolved`. Las visitas fuera del marco quedan nulas.
"""

from __future__ import annotations

import polars as pl

from ja.config.models import FrameworkConfig

TYPES = ("High-value", "Friction", "Unresolved", "Exploratory", "Quick answer")


def journey_type(fw: FrameworkConfig) -> pl.Expr:
    """Expresión sobre las columnas de `ja.framework.stages`."""
    gain = pl.col("stage_gain").fill_null(0)
    read = pl.col("read_pages")
    quick = (read == 1) if fw.quick_answer else pl.lit(False)
    return (
        pl.when(pl.col("consumer_state").is_null())
        .then(pl.lit(None, dtype=pl.String))
        .when(pl.col("reached_next_action") == 1)
        .then(pl.lit("High-value"))
        .when((pl.col("stage_moves_back") >= fw.friction_min_backtracks) & (gain <= 0))
        .then(pl.lit("Friction"))
        .when(read == 0)
        .then(pl.lit("Unresolved"))
        .when((gain > 0) | (read >= fw.explore_min_pages))
        .then(pl.lit("Exploratory"))
        .when(quick)
        .then(pl.lit("Quick answer"))
        .otherwise(pl.lit("Unresolved"))
        .alias("journey_type")
    )
