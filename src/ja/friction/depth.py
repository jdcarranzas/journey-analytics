"""Profundidad (`engagement_depth`, spec 04 §1).

Por grupo y k = 1…`engagement.max_position`:

- `reach_steps` = S(k): fracción de las sesiones del grupo con ≥ k pasos (`n_steps`); S(1) = 1.
- `reach_distinct_pages`: fracción con ≥ k páginas distintas (`n_distinct_states`).
- `left_after_first_page` = 1 − S(2), el KPI "se van tras la primera página"; constante en las filas del grupo.

Las tasas de Friction se guardan como fracción (0–1).
"""

from __future__ import annotations

import polars as pl

DEPTH_COLUMNS = ["k", "sessions", "sessions_reaching", "reach_steps", "reach_distinct_pages", "left_after_first_page"]


def engagement_depth(sessions: pl.DataFrame, max_position: int) -> pl.DataFrame:
    n = sessions.height
    steps = sessions["n_steps"]
    distinct = sessions["n_distinct_states"]
    s2 = int((steps >= 2).sum()) / n if n else None
    rows = [
        {
            "k": k,
            "sessions": n,
            "sessions_reaching": int((steps >= k).sum()),
            "reach_steps": int((steps >= k).sum()) / n if n else None,
            "reach_distinct_pages": int((distinct >= k).sum()) / n if n else None,
            "left_after_first_page": 1 - s2 if s2 is not None else None,
        }
        for k in range(1, max_position + 1)
    ]
    schema = {
        "k": pl.Int64, "sessions": pl.Int64, "sessions_reaching": pl.Int64, "reach_steps": pl.Float64,
        "reach_distinct_pages": pl.Float64, "left_after_first_page": pl.Float64,
    }  # fmt: skip
    return pl.DataFrame(rows, schema=schema, orient="row").select(DEPTH_COLUMNS)
