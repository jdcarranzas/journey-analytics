"""Reglas simples de crédito (spec 05 §2, D6 de la tanda 05), para ver si el removal effect cuenta la misma historia.

Sobre las sesiones cuyo primer absorbente es la meta, con sus páginas antes de ella: la cadena de la meta, así que en
una `return` es la sesión completa. Una sesión que llega a la meta sin pasar antes por ninguna página no cuenta.

- `first_touch` / `last_touch`: fracción de esas sesiones cuya primera / última página es ésta.
- `linear`: cada sesión reparte 1 entre sus páginas **distintas**.
- `_content`: la misma regla mirando solo las páginas de contenido; nulas en las demás páginas.

Cada regla suma 1 por meta y grupo, o es nula si nadie llega a la meta.
"""

from __future__ import annotations

import math
from collections import defaultdict

import polars as pl

from ja.friction.markov import SESSION_KEY
from ja.paths.chain import DECIMALS

RULES = ["first_touch", "last_touch", "linear"]
RULE_COLUMNS = [*RULES, *(f"{r}_content" for r in RULES)]


def simple_rules(steps: pl.DataFrame, goal: str, pages: pl.DataFrame) -> pl.DataFrame:
    """`pages`: `state`, `is_content` (una fila por página de la cadena). Devuelve `pages` con las 6 reglas."""
    winners = steps.filter((pl.col("terminal") == goal).any().over(SESSION_KEY) & pl.col("terminal").is_null())
    content = pages.filter("is_content")["state"].to_list()
    every = _rules(winners, "")
    only_content = _rules(winners.filter(pl.col("state").is_in(content)), "_content")
    out = pages.join(every, on="state", how="left").join(only_content, on="state", how="left")
    # una página sin crédito tiene 0; si nadie llega, la regla queda nula
    fill = [pl.col(r).fill_null(0.0) for r in RULES if every.height]
    fill += [
        pl.when(pl.col("is_content")).then(pl.col(c).fill_null(0.0) if only_content.height else pl.col(c)).alias(c)
        for c in (f"{r}_content" for r in RULES)
    ]
    return out.with_columns(fill).with_columns(pl.col(RULE_COLUMNS).round(DECIMALS))


def _rules(visits: pl.DataFrame, suffix: str) -> pl.DataFrame:
    """Las tres reglas sobre `visits` (una fila por página visitada antes de la meta, en orden por `run_idx`)."""
    names = [f"{r}{suffix}" for r in RULES]
    schema = {"state": pl.String} | dict.fromkeys(names, pl.Float64)
    n = visits.select(SESSION_KEY).unique().height
    if n == 0:
        return pl.DataFrame(schema=schema)
    ordered = visits.sort([*SESSION_KEY, "run_idx"])
    first = ordered.group_by(SESSION_KEY).agg(pl.col("state").first()).group_by("state").len()
    last = ordered.group_by(SESSION_KEY).agg(pl.col("state").last()).group_by("state").len()
    distinct = ordered.select(*SESSION_KEY, "state").unique()
    per_k = distinct.with_columns(pl.len().over(SESSION_KEY).alias("k")).group_by("state", "k").len().sort("state", "k")
    linear: dict[str, list[float]] = defaultdict(list)
    for state, k, count in per_k.iter_rows():
        linear[state].append(count / k)  # suma exacta por (página, k): no depende del orden de las sesiones
    counts = {"first": dict(first.iter_rows()), "last": dict(last.iter_rows())}
    rows = [
        (s, counts["first"].get(s, 0) / n, counts["last"].get(s, 0) / n, math.fsum(v) / n)
        for s, v in sorted(linear.items())
    ]
    return pl.DataFrame(rows, schema=schema, orient="row")
