"""Clave de ruta de cada sesión y su comportamiento (spec 05 §1), sobre `runs`.

- Meta primaria: solo el descubrimiento, los pasos antes de la meta sin `key_exclude`. Meta `return`: toda la sesión.
- Los pasos que quedan seguidos e iguales al excluir o agrupar cuentan como uno.
- El comportamiento (`path_steps`, `path_revisits`, `path_pingpong`) se mide en esos pasos con los nodos originales y
  sin el corte de `max_steps` (D4 de la tanda 05).
"""

from __future__ import annotations

from collections.abc import Sequence

import polars as pl

from ja.builder.sessions import PATH_SEPARATOR
from ja.config.models import PathGroupingConfig
from ja.friction.groups import SESSION_KEY

FUNNEL_ONLY = "(funnel only — no discovery)"
MORE = "…"


def session_routes(
    runs: pl.DataFrame, goal_nodes: Sequence[str], exclude: Sequence[str], grouping: PathGroupingConfig
) -> pl.DataFrame:
    """Una fila por sesión: `path_key, route_steps, path_steps, path_revisits, path_pingpong`."""
    goal_at = pl.col("run_idx").filter(pl.col("state").is_in(list(goal_nodes))).min().over(SESSION_KEY)
    kept = (
        runs.select(*SESSION_KEY, "run_idx", "state")
        .sort([*SESSION_KEY, "run_idx"])
        .filter((goal_at.is_null() | (pl.col("run_idx") < goal_at)) & ~pl.col("state").is_in(list(exclude)))
        .filter(_changes("state"))
    )
    behavior = (
        kept.with_columns(
            (pl.int_range(pl.len()).over([*SESSION_KEY, "state"]) > 0).alias("_revisit"),
            (pl.col("state") == pl.col("state").shift(2).over(SESSION_KEY)).fill_null(False).alias("_pingpong"),
        )
        .group_by(SESSION_KEY)
        .agg(
            pl.len().cast(pl.Int64).alias("path_steps"),
            pl.col("_revisit").sum().cast(pl.Int64).alias("path_revisits"),
            pl.col("_pingpong").sum().cast(pl.Int64).alias("path_pingpong"),
        )
    )
    default = pl.col("state") if grouping.unmapped_label is None else pl.lit(grouping.unmapped_label)
    pages = (
        kept.with_columns(pl.col("state").replace_strict(grouping.map, default=default, return_dtype=pl.String))
        .filter(_changes("state"))
        .group_by(SESSION_KEY, maintain_order=True)
        .agg(pl.col("state"))
    )
    limit = grouping.max_steps
    shown = pl.col("state").list.head(limit).list.join(PATH_SEPARATOR)
    is_long = pl.col("state").list.len() > limit
    keys = pages.select(
        *SESSION_KEY,
        pl.when(is_long).then(shown + PATH_SEPARATOR + MORE).otherwise(shown).alias("path_key"),
        pl.min_horizontal(pl.col("state").list.len(), limit + 1).cast(pl.Int64).alias("route_steps"),
    )
    return (
        runs.select(SESSION_KEY)
        .unique()
        .join(keys, on=SESSION_KEY, how="left")
        .join(behavior, on=SESSION_KEY, how="left")
        .with_columns(pl.col("path_key").fill_null(FUNNEL_ONLY), pl.col(pl.Int64).fill_null(0))
        .sort(SESSION_KEY)
    )


def _changes(column: str) -> pl.Expr:
    """El paso es distinto del anterior de su sesión."""
    return pl.col(column).ne_missing(pl.col(column).shift(1).over(SESSION_KEY))
