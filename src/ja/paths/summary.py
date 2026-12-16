"""Ranking de rutas (`path_summary`, spec 05 §1.1, 09 D07–D09): una fila por ruta de un grupo y una meta.

- Volumen y tasa de la meta, con Wilson por sesiones y por usuarios (usuarios que la lograron en esa ruta / usuarios
  de la ruta).
- "(funnel only — no discovery)" se reporta, pero no pesa en `base_rate` ni tiene ranking, `efficiency_tier` ni
  `friction`: es la ausencia de ruta, no una ruta (D09).
- `efficiency_tier`: `better` si todo el IC (sesiones) queda sobre `base_rate`; `worse` si queda debajo.
- `efficiency_rank` solo entre elegibles, por `ci_low` desc, `sessions` desc, `path_key`; `volume_rank` por `sessions`
  desc, `path_key`.
- Comportamiento: promedios por sesión de los pasos de la ruta (D4); `friction` por terciles de `loops_per_session`
  entre las rutas elegibles (D10), nula en todas si hay menos de 3 (D5) o si `loops_per_session` no varía entre
  ellas: sin variación los terciles no dicen nada (JA-40a).
"""

from __future__ import annotations

import polars as pl

from ja.config.models import ThresholdsConfig
from ja.paths.routes import FUNNEL_ONLY
from ja.stats import wilson

DECIMALS = 10  # sqrt: el IC de 0 de n debe dar 0 exacto, no 1e-17
SUMMARY_COLUMNS = [
    "path_key", "route_steps", "sessions", "users", "goal_sessions", "goal_rate", "ci_low", "ci_high", "ci_low_users",
    "ci_high_users", "base_rate", "base_rate_same_length", "efficiency_tier", "eligible", "efficiency_rank",
    "volume_rank", "avg_steps", "avg_revisits", "avg_pingpong", "pct_with_loop", "loops_per_session", "friction",
    "low_confidence",
]  # fmt: skip
MIN_TERCILE_ROUTES = 3
FRICTION_LEVELS = ("Low", "Medium", "High")


def path_summary(sessions: pl.DataFrame, thresholds: ThresholdsConfig) -> pl.DataFrame:
    """`sessions` del grupo con `user_id`, `reached` y las columnas de `session_routes`."""
    loops = pl.col("path_revisits") + pl.col("path_pingpong")
    routes = (
        sessions.group_by("path_key")
        .agg(
            pl.col("route_steps").first(),
            pl.len().cast(pl.Int64).alias("sessions"),
            pl.col("user_id").n_unique().cast(pl.Int64).alias("users"),
            pl.col("reached").sum().cast(pl.Int64).alias("goal_sessions"),
            pl.col("user_id").filter("reached").n_unique().cast(pl.Int64).alias("_goal_users"),
            pl.col("path_steps").mean().alias("avg_steps"),
            pl.col("path_revisits").mean().alias("avg_revisits"),
            pl.col("path_pingpong").mean().alias("avg_pingpong"),
            (loops > 0).mean().alias("pct_with_loop"),
            loops.mean().alias("loops_per_session"),
        )
        .sort("path_key")
    )
    routes = _with_wilson(routes)
    ranked = pl.col("path_key") != FUNNEL_ONLY
    rate = pl.col("goal_sessions").filter(ranked).sum() / pl.col("sessions").filter(ranked).sum()
    eligible = (pl.col("sessions") >= thresholds.min_sessions) & (pl.col("users") >= thresholds.min_users)
    routes = routes.with_columns(
        (pl.col("goal_sessions") / pl.col("sessions")).alias("goal_rate"),
        rate.alias("base_rate"),
        pl.when(ranked).then(rate.over(ranked, "route_steps")).alias("base_rate_same_length"),
        eligible.alias("eligible"),
    ).with_columns(
        pl.when(~ranked | pl.col("base_rate").is_null())
        .then(None)
        .when(pl.col("ci_low") > pl.col("base_rate"))
        .then(pl.lit("better"))
        .when(pl.col("ci_high") < pl.col("base_rate"))
        .then(pl.lit("worse"))
        .otherwise(pl.lit("similar"))
        .alias("efficiency_tier"),
        (~eligible).alias("low_confidence"),
    )
    efficiency = _rank(routes.filter(ranked & eligible), ["ci_low", "sessions", "path_key"], "efficiency_rank")
    volume = _rank(routes.filter(ranked), ["sessions", "path_key"], "volume_rank")
    return (
        routes.join(efficiency, on="path_key", how="left")
        .join(volume, on="path_key", how="left")
        .join(_friction(efficiency.join(routes, on="path_key")), on="path_key", how="left")
        .with_columns(pl.col("base_rate").cast(pl.Float64))
        .select(SUMMARY_COLUMNS)
    )


def _with_wilson(routes: pl.DataFrame) -> pl.DataFrame:
    by_sessions = [wilson(x, n) for x, n in routes.select("goal_sessions", "sessions").iter_rows()]
    by_users = [wilson(x, n) for x, n in routes.select("_goal_users", "users").iter_rows()]
    columns = {
        "ci_low": [lo for lo, _ in by_sessions], "ci_high": [hi for _, hi in by_sessions],
        "ci_low_users": [lo for lo, _ in by_users], "ci_high_users": [hi for _, hi in by_users],
    }  # fmt: skip
    return routes.with_columns(pl.Series(k, v, dtype=pl.Float64).round(DECIMALS) for k, v in columns.items())


def terciles(values: list[float]) -> list[str]:
    """Low / Medium / High por terciles con rango más cercano: cortes en los valores ⌈n/3⌉ y ⌈2n/3⌉ (ordenados).

    Valores iguales caen siempre en el mismo nivel; con todos iguales, todos son Low.
    """
    ordered = sorted(values)
    n = len(ordered)
    low, medium = ordered[-(-n // 3) - 1], ordered[-(-2 * n // 3) - 1]
    return [
        FRICTION_LEVELS[0] if v <= low else FRICTION_LEVELS[1] if v <= medium else FRICTION_LEVELS[2] for v in values
    ]


def _friction(eligible: pl.DataFrame) -> pl.DataFrame:
    if eligible.height < MIN_TERCILE_ROUTES or eligible["loops_per_session"].n_unique() == 1:
        return pl.DataFrame(schema={"path_key": pl.String, "friction": pl.String})
    levels = terciles(eligible["loops_per_session"].to_list())
    return eligible.select("path_key", pl.Series("friction", levels, dtype=pl.String))


def _rank(routes: pl.DataFrame, order: list[str], name: str) -> pl.DataFrame:
    """Posición 1..n; las columnas numéricas de `order` van de mayor a menor y `path_key` de menor a mayor."""
    descending = [column != "path_key" for column in order]
    ordered = routes.sort(order, descending=descending)
    return ordered.select("path_key", pl.int_range(1, pl.len() + 1, dtype=pl.Int64).alias(name))
