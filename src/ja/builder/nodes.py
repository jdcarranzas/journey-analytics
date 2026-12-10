"""Normalización de nodos y tope por usuarios (spec 01 §2)."""

from __future__ import annotations

import polars as pl

from ja.config import MISSING, Journey


def _canonical_variants(states: pl.DataFrame) -> dict[str, str]:
    """Para cada nombre en minúsculas, la variante más frecuente (desempate alfabético)."""
    counts = (
        states.filter(pl.col("state") != MISSING)
        .group_by("state")
        .agg(pl.len().alias("hits"))
        .with_columns(pl.col("state").str.to_lowercase().alias("key"))
        .sort(["key", "hits", "state"], descending=[False, True, False])
    )
    canonical = counts.group_by("key", maintain_order=True).agg(pl.col("state").first().alias("canonical"))
    lookup = dict(zip(canonical["key"].to_list(), canonical["canonical"].to_list(), strict=True))
    return {s: lookup[k] for s, k in zip(counts["state"].to_list(), counts["key"].to_list(), strict=True)}


def normalize_states(frame: pl.DataFrame, journey: Journey) -> pl.DataFrame:
    """`state` desde `state_raw`: trim, `_MISSING`, variantes de mayúsculas y `nodes.map`."""
    nodes = journey.config.nodes
    trimmed = pl.col("state_raw").str.strip_chars()
    unclassified = list(nodes.unclassified_values)
    if nodes.case_insensitive:
        is_unclassified = trimmed.str.to_lowercase().is_in([v.lower() for v in unclassified])
    else:
        is_unclassified = trimmed.is_in(unclassified)
    missing = trimmed.is_null() | (trimmed == "") | is_unclassified
    frame = frame.with_columns(pl.when(missing).then(pl.lit(MISSING)).otherwise(trimmed).alias("state"))
    if nodes.case_insensitive:
        variants = _canonical_variants(frame.select("state"))
        frame = frame.with_columns(pl.col("state").replace(variants))
    if nodes.map:
        frame = frame.with_columns(pl.col("state").replace(nodes.map))
    return frame


def apply_node_cap(frame: pl.DataFrame, journey: Journey) -> tuple[pl.DataFrame, pl.DataFrame | None]:
    """Tope `nodes.top_n_by_users`: el resto pasa a la etiqueta "Other"; los protegidos se conservan."""
    top_n = journey.config.nodes.top_n_by_users
    if top_n is None:
        return frame, None
    protected = set(journey.derived.protected_nodes)
    ranking = (
        frame.filter(pl.col("state") != MISSING)
        .group_by("state")
        .agg(pl.col("user_id").n_unique().cast(pl.Int64).alias("users"))
        .sort(["users", "state"], descending=[True, False])
        .with_columns(pl.int_range(1, pl.len() + 1, dtype=pl.Int64).alias("rank"))
        .rename({"state": "node"})
    )
    in_top = pl.col("rank") <= top_n
    is_protected = pl.col("node").is_in(sorted(protected))
    ranking = ranking.with_columns(
        (in_top | is_protected).alias("kept"),
        pl.when(in_top)
        .then(pl.lit("top_n"))
        .when(is_protected)
        .then(pl.lit("protected"))
        .otherwise(pl.lit("outside_top_n"))
        .alias("reason"),
    )
    dropped = ranking.filter(~pl.col("kept")).get_column("node").to_list()
    label = journey.config.nodes.resolved_other_label()
    frame = frame.with_columns(
        pl.when(pl.col("state").is_in(dropped)).then(pl.lit(label)).otherwise(pl.col("state")).alias("state")
    )
    ranking = ranking.select(
        pl.lit(journey.config.journey_id).alias("journey_id"), "node", "users", "rank", "kept", "reason"
    )
    return frame, ranking


def framework_warnings(frame: pl.DataFrame, journey: Journey) -> list[str]:
    """Aviso (no error) si un nodo del marco no aparece en los datos (spec 02 §4.5)."""
    framework = journey.config.framework
    if framework is None:
        return []
    present = set(frame.get_column("state").unique().to_list())
    return [
        f"framework: el nodo '{node}' no aparece en los datos"
        for node in sorted(set(framework.all_nodes()))
        if node not in present
    ]
