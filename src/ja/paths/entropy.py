"""Diversidad de rutas (`path_entropy`, spec 05 §1.2): ¿hay un camino típico o cada quien hace el suyo?

Por meta y grupo, para `group` ∈ {all, achieved, not_achieved}. "(funnel only — no discovery)" no cuenta: no es una
ruta.
Sin sesiones en un `group`, la fila queda con 0 sesiones y entropías nulas.
"""

from __future__ import annotations

import polars as pl

from ja.paths.routes import FUNNEL_ONLY
from ja.stats import entropy_bits, normalized_entropy, paths_for_share

DECIMALS = 10  # log2
SUBSETS = {"all": pl.lit(True), "achieved": pl.col("reached"), "not_achieved": ~pl.col("reached")}
SCHEMA = {
    "group": pl.String, "sessions": pl.Int64, "distinct_paths": pl.Int64, "entropy_bits": pl.Float64,
    "normalized_entropy": pl.Float64, "paths_for_80pct": pl.Int64,
}  # fmt: skip


def path_entropy(sessions: pl.DataFrame) -> pl.DataFrame:
    routes = sessions.filter(pl.col("path_key") != FUNNEL_ONLY)
    rows: list[tuple[object, ...]] = []
    for name, subset in SUBSETS.items():
        counts = routes.filter(subset).group_by("path_key").len()["len"].sort().to_list()
        if not counts:
            rows.append((name, 0, 0, None, None, None))
            continue
        entropy = (round(entropy_bits(counts), DECIMALS), round(normalized_entropy(counts), DECIMALS))
        rows.append((name, sum(counts), len(counts), *entropy, paths_for_share(counts, 0.8)))
    return pl.DataFrame(rows, schema=SCHEMA, orient="row")
