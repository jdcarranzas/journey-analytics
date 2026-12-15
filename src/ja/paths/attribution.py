"""Crédito por página (`attribution`, spec 05 §2, 09 D11): cuánto baja la llegada a la meta si una página desaparece.

- `removal_effect` = 1 − p'(meta | Start) / p(meta | Start), con p' quitando la página (quien iba a ella sale).
- `removal_share` reparte entre todas las páginas; `content_share`, solo entre las de contenido (sin estructurales,
  nodos de inicio, terminales ni páginas con menos de `min_page_sessions` sesiones).
- `sessions_with_state`: sesiones del grupo que visitan la página (también después de la meta), como en `step_metrics`.
- `removal_effect_per_reach` = `removal_effect` / (`sessions_with_state` / sesiones del grupo): cuánto ayuda a quien
  pasa, separado de cuánto se pierde en total, que crece con el tráfico (D1 de la tanda 05).
- Si p(meta | Start) = 0, los efectos son 0 y los shares, nulos.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import polars as pl

from ja.friction.markov import SESSION_KEY
from ja.paths.bootstrap import Bootstrap
from ja.paths.chain import DECIMALS, FloatArray, Flows, Solution, removal
from ja.paths.rules import RULE_COLUMNS, simple_rules

ATTRIBUTION_COLUMNS = [
    "state", "sessions_with_state", "is_content", "p_goal_from_start", "removal_effect", "re_low", "re_high",
    "removal_share", "content_share", "removal_effect_per_reach", *RULE_COLUMNS,
]  # fmt: skip


@dataclass(frozen=True)
class Pages:
    """Lo que las tablas por página necesitan saber de cada estado de la cadena, salvo `Start`."""

    frame: pl.DataFrame  # `state`, `sessions_with_state`, `is_content`

    @classmethod
    def of(cls, flows: Flows, runs: pl.DataFrame, not_content: set[str], min_sessions: int) -> Pages:
        """`runs` del grupo: `sessions_with_state` cuenta toda visita a la página, como `step_metrics.sessions`."""
        visits = runs.group_by("state").agg(
            pl.struct(SESSION_KEY).n_unique().cast(pl.Int64).alias("sessions_with_state")
        )
        frame = (
            pl.DataFrame({"state": flows.states[1:]})
            .join(visits, on="state", how="left", maintain_order="left")
            .with_columns(
                (~pl.col("state").is_in(sorted(not_content)) & (pl.col("sessions_with_state") >= min_sessions)).alias(
                    "is_content"
                )
            )
        )
        return cls(frame)

    def share(self, values: np.ndarray, only_content: bool) -> pl.Series:  # type: ignore[type-arg]
        """`values` (uno por página) dividido entre su suma, entre todas las páginas o solo las de contenido."""
        mask = self.frame["is_content"].to_numpy() if only_content else np.ones(len(values), dtype=bool)
        total = float(values[mask].sum())
        shares = [float(v) / total if ok and total > 0 else None for v, ok in zip(values, mask, strict=True)]
        return pl.Series(shares, dtype=pl.Float64)


def removal_effects(solution: Solution, goal: int) -> FloatArray:
    """`removal_effect` de cada página (sin `Start`); 0 si nadie llega a la meta."""
    p_start = float(solution.probs[0, goal])
    lost = removal(solution, goal)[1:]
    return lost / p_start if p_start > 0 else np.zeros(len(lost))


def attribution(
    flows: Flows,
    solution: Solution,
    pages: Pages,
    group_sessions: int,
    steps: pl.DataFrame,
    boot: Bootstrap | None = None,
) -> pl.DataFrame:
    """Crédito de cada página; `steps` son los pasos de la cadena (para las reglas simples). Sin `boot`, IC nulos."""
    goal = flows.goal_column
    assert goal is not None, "attribution necesita una meta"
    p_start = float(solution.probs[0, goal])
    effects = removal_effects(solution, goal)
    nulls = [None] * len(effects)
    low, high = (nulls, nulls) if boot is None else boot.intervals(flows, lambda s: removal_effects(s, goal))
    reach = pages.frame["sessions_with_state"].to_numpy() / group_sessions
    frame = pages.frame.with_columns(
        pl.lit(p_start).alias("p_goal_from_start"),
        pl.Series("removal_effect", effects, dtype=pl.Float64),
        pl.Series("re_low", low, dtype=pl.Float64),
        pl.Series("re_high", high, dtype=pl.Float64),
        pages.share(effects, only_content=False).alias("removal_share"),
        pages.share(effects, only_content=True).alias("content_share"),
        pl.Series("removal_effect_per_reach", effects / reach, dtype=pl.Float64),
    )
    floats = ["p_goal_from_start", "removal_effect", "removal_share", "content_share", "removal_effect_per_reach"]
    frame = simple_rules(steps, flows.terminals.labels[goal], frame)
    return frame.with_columns(pl.col(floats).round(DECIMALS)).select(ATTRIBUTION_COLUMNS)
