"""Volumen diario contra lo esperado (`eda_daily`, spec 03 §1).

Nivel esperado de un día `d` (para `sessions` y para `hits` por separado):

1. Vecinos = los mismos días de la semana en ±4 semanas (`d ± 7k`, k = 1…4) que caen en la ventana y tienen datos.
2. `base` = mediana del valor en los vecinos (patrón del día de la semana).
3. `nivel(x)` = mediana móvil centrada de 7 días (`x − 3 … x + 3`, solo días con datos).
4. Esperado = `base · nivel(d) / mediana(nivel(vecinos))`: el patrón del día de la semana llevado al nivel local de `d`
   (así una tendencia no se confunde con un día inusual).

Casos de borde:
- Sin vecinos (ventana de menos de 8 días o todos sus vecinos faltan): esperado y z nulos, `is_anomalous = false`.
- Si la mediana del nivel de los vecinos es 0, el esperado es `base` (sin escalar).
- Día faltante (sin hits): valores en 0, `is_missing = true`, esperado calculado, z nulo y `is_anomalous = false` (ya se
  marca como faltante; no se cuenta dos veces). Los faltantes no cuentan como vecinos ni en la mediana móvil.
- z robusto con `ja.stats.robust_z` sobre los días con dato y esperado. Con MAD = 0, un residuo distinto de 0 da ±inf.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import date, timedelta
from statistics import median

import polars as pl

from ja.stats import robust_z

Z_ANOMALY = 3.5
NEIGHBOR_WEEKS = 4
ROLLING_HALF = 3

DAILY_COLUMNS = [
    "journey_id", "date", "hits", "sessions", "users", "hits_per_session", "sessions_expected", "hits_expected",
    "sessions_z", "hits_z", "is_missing", "is_anomalous",
]  # fmt: skip


def _rolling_median(values: Sequence[float | None], i: int) -> float | None:
    window = [v for v in values[max(0, i - ROLLING_HALF) : i + ROLLING_HALF + 1] if v is not None]
    return median(window) if window else None


def expected_levels(values: Sequence[float | None]) -> list[float | None]:
    """Nivel esperado de cada día de una serie diaria consecutiva (`None` = día faltante)."""
    n = len(values)
    level = [_rolling_median(values, i) for i in range(n)]
    out: list[float | None] = []
    for i in range(n):
        offsets = [7 * k * sign for k in range(1, NEIGHBOR_WEEKS + 1) for sign in (-1, 1)]
        neighbors = [i + o for o in offsets if 0 <= i + o < n and values[i + o] is not None]
        own_level = level[i]
        if not neighbors or own_level is None:
            out.append(None)
            continue
        base = median(v for j in neighbors if (v := values[j]) is not None)
        reference = median(lv for j in neighbors if (lv := level[j]) is not None)
        out.append(base * own_level / reference if reference > 0 else base)
    return out


def robust_scores(values: Sequence[float | None], expected: Sequence[float | None]) -> list[float | None]:
    """z robusto de los días con dato y esperado; `None` en los demás."""
    pairs = [
        (i, v, e) for i, (v, e) in enumerate(zip(values, expected, strict=True)) if v is not None and e is not None
    ]
    scores = robust_z([v for _, v, _ in pairs], [e for _, _, e in pairs])
    out: list[float | None] = [None] * len(values)
    for (i, _, _), z in zip(pairs, scores, strict=True):
        out[i] = z
    return out


def _is_anomalous(*scores: float | None) -> bool:
    return any(z is not None and (math.isinf(z) or abs(z) > Z_ANOMALY) for z in scores)


def build_eda_daily(base: pl.DataFrame, first_day: date, last_day: date, journey_id: str) -> pl.DataFrame:
    """Una fila por día de la ventana (por fecha del hit); los días sin hits aparecen con 0 y `is_missing`."""
    counts = base.group_by("date").agg(
        pl.len().cast(pl.Int64).alias("hits"),
        pl.struct("user_id", "session_id").n_unique().cast(pl.Int64).alias("sessions"),
        pl.col("user_id").n_unique().cast(pl.Int64).alias("users"),
    )
    by_day = {row["date"]: row for row in counts.to_dicts()}
    days = [first_day + timedelta(days=i) for i in range((last_day - first_day).days + 1)]
    series: dict[str, list[float | None]] = {}
    for metric in ("sessions", "hits"):
        series[metric] = [float(by_day[d][metric]) if d in by_day else None for d in days]
    expected = {m: expected_levels(v) for m, v in series.items()}
    z = {m: robust_scores(series[m], expected[m]) for m in series}
    rows: list[dict[str, object]] = []
    for i, day in enumerate(days):
        found = by_day.get(day)
        hits = found["hits"] if found else 0
        sessions = found["sessions"] if found else 0
        rows.append(
            {
                "journey_id": journey_id, "date": day, "hits": hits, "sessions": sessions,
                "users": found["users"] if found else 0,
                "hits_per_session": hits / sessions if sessions else None,
                "sessions_expected": expected["sessions"][i], "hits_expected": expected["hits"][i],
                "sessions_z": z["sessions"][i], "hits_z": z["hits"][i], "is_missing": found is None,
                "is_anomalous": found is not None and _is_anomalous(z["sessions"][i], z["hits"][i]),
            }
        )  # fmt: skip
    schema = {
        "journey_id": pl.String, "date": pl.Date, "hits": pl.Int64, "sessions": pl.Int64, "users": pl.Int64,
        "hits_per_session": pl.Float64, "sessions_expected": pl.Float64, "hits_expected": pl.Float64,
        "sessions_z": pl.Float64, "hits_z": pl.Float64, "is_missing": pl.Boolean, "is_anomalous": pl.Boolean,
    }  # fmt: skip
    return pl.DataFrame(rows, schema=schema, orient="row").select(DAILY_COLUMNS)
