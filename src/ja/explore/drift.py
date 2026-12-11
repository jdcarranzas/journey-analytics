"""Deriva de navegación (`eda_navigation_drift`, spec 03 §6).

Transiciones = pasos seguidos de una visita de `eda_base` (se colapsan los hits repetidos de la misma página y se quita
`_MISSING`), en la semana (lunes) del hit de destino. Entradas = la primera página de cada visita, en la semana de su
primer hit. Todo se compara contra la **ventana completa** (JS base 2, `ja.stats.js_divergence`):

- `js_flow`: por página de origen, JS entre "a dónde van" esa semana y en la ventana, ponderado por las transiciones de
  la semana desde esa página.
- `js_joint`: JS entre todas las transiciones (origen, destino) de la semana y de la ventana.
- `js_entry`: JS entre las páginas de entrada de la semana y de la ventana.
- `js_flow_noise`: mediana de `js_flow` en 50 réplicas multinomiales con el volumen de la semana por origen y la
  distribución de la ventana (generador `rng_for(run.seed, "explore.drift")`; semanas y orígenes en orden).
- `js_flow_excess` = `js_flow − js_flow_noise`; `flow_z` = z robusto del exceso contra su mediana, solo entre semanas
  completas (nulo en las parciales); `is_drift_week` si `flow_z` > 3.5.
- `top_drift_node`: el origen con mayor exceso ponderado (peso × (JS − mediana del JS simulado)); desempate por nombre.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date
from statistics import median

import numpy as np
import polars as pl

from ja.explore.card import CardRow
from ja.stats import js_divergence, rng_for, robust_z

SESSION_KEY = ["user_id", "session_id"]
MISSING = "_MISSING"
REPLICAS = 50
Z_DRIFT = 3.5
FLOAT_DECIMALS = 10
DRIFT_COLUMNS = [
    "journey_id", "week", "complete_week", "transitions", "js_flow", "js_joint", "js_entry", "js_flow_noise",
    "js_flow_excess", "flow_z", "is_drift_week", "top_drift_node",
]  # fmt: skip

Flows = dict[str, Counter[str]]


def transitions_and_entries(base: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    """(`week, src, dst`) por paso seguido y (`week, state`) por visita, en el orden de `eda_base`."""
    named = base.filter(pl.col("state") != MISSING)
    prev = pl.col("state").shift(1).over(SESSION_KEY)
    steps = named.filter(prev.is_null() | (pl.col("state") != prev))
    pairs = steps.select(
        pl.col("week").shift(-1).over(SESSION_KEY).alias("week"),
        pl.col("state").alias("src"),
        pl.col("state").shift(-1).over(SESSION_KEY).alias("dst"),
    ).filter(pl.col("dst").is_not_null())
    entries = named.group_by(SESSION_KEY, maintain_order=True).agg(pl.col("week").first(), pl.col("state").first())
    return pairs, entries.select("week", "state")


@dataclass(frozen=True)
class WeekDrift:
    js_flow: float
    js_noise: float
    top_node: str | None


def _flow_js(week: Flows, window: Flows, sources: list[str]) -> tuple[float, dict[str, float]]:
    total = sum(sum(week[s].values()) for s in sources)
    per: dict[str, float] = {}
    for s in sources:
        dests = sorted(window[s])
        per[s] = js_divergence([week[s][d] for d in dests], [window[s][d] for d in dests])
    return sum(sum(week[s].values()) / total * per[s] for s in sources), per


def week_drift(week: Flows, window: Flows, rng: np.random.Generator, replicas: int = REPLICAS) -> WeekDrift:
    """`js_flow`, su ruido multinomial y la página con mayor exceso para una semana con transiciones."""
    sources = sorted(s for s in week if sum(week[s].values()))
    js_flow, per = _flow_js(week, window, sources)
    noise: list[float] = []
    per_noise: dict[str, list[float]] = {s: [] for s in sources}
    for _ in range(replicas):
        sample: Flows = {}
        for s in sources:
            dests = sorted(window[s])
            p = np.array([window[s][d] for d in dests], dtype=float)
            counts = rng.multinomial(sum(week[s].values()), p / p.sum())
            sample[s] = Counter({d: int(c) for d, c in zip(dests, counts, strict=True)})
        value, sim = _flow_js(sample, window, sources)
        noise.append(value)
        for s in sources:
            per_noise[s].append(sim[s])
    total = sum(sum(week[s].values()) for s in sources)
    excess = {s: sum(week[s].values()) / total * (per[s] - median(per_noise[s])) for s in sources}
    top = min(sources, key=lambda s: (-excess[s], s)) if sources else None
    return WeekDrift(js_flow, median(noise), top)


def _flows(pairs: pl.DataFrame) -> Flows:
    out: Flows = {}
    for src, dst, n in pairs.group_by("src", "dst").len().iter_rows():
        out.setdefault(src, Counter())[dst] += n
    return out


def _joint_js(week: Flows, window: Flows) -> float:
    keys = sorted((s, d) for s in window for d in window[s])
    return js_divergence([week.get(s, Counter())[d] for s, d in keys], [window[s][d] for s, d in keys])


def build_navigation_drift(base: pl.DataFrame, complete_weeks: list[date], seed: int, journey_id: str) -> pl.DataFrame:
    pairs, entries = transitions_and_entries(base)
    window = _flows(pairs)
    entry_window = Counter(entries["state"].to_list())
    states = sorted(entry_window)
    rng = rng_for(seed, "explore.drift")
    rows: list[dict[str, object]] = []
    weeks = sorted({*pairs["week"].unique().to_list(), *entries["week"].unique().to_list()})
    for week in weeks:
        flows = _flows(pairs.filter(pl.col("week") == week))
        n = sum(sum(c.values()) for c in flows.values())
        drift = week_drift(flows, window, rng) if n else None
        entry_week = Counter(entries.filter(pl.col("week") == week)["state"].to_list())
        rows.append(
            {
                "journey_id": journey_id, "week": week, "complete_week": week in complete_weeks, "transitions": n,
                "js_flow": drift.js_flow if drift else None, "js_joint": _joint_js(flows, window) if n else None,
                "js_entry": js_divergence([entry_week[s] for s in states], [entry_window[s] for s in states])
                if entry_week else None,
                "js_flow_noise": drift.js_noise if drift else None,
                "js_flow_excess": drift.js_flow - drift.js_noise if drift else None,
                "top_drift_node": drift.top_node if drift else None,
            }
        )  # fmt: skip
    _add_z(rows)
    schema = {
        "journey_id": pl.String, "week": pl.Date, "complete_week": pl.Boolean, "transitions": pl.Int64,
        "js_flow": pl.Float64, "js_joint": pl.Float64, "js_entry": pl.Float64, "js_flow_noise": pl.Float64,
        "js_flow_excess": pl.Float64, "flow_z": pl.Float64, "is_drift_week": pl.Boolean, "top_drift_node": pl.String,
    }  # fmt: skip
    # log2 puede variar en el último ulp entre plataformas: con el redondeo, el golden es igual en Windows y Linux.
    floats = ["js_flow", "js_joint", "js_entry", "js_flow_noise", "js_flow_excess", "flow_z"]
    frame = pl.DataFrame(rows, schema=schema, orient="row").with_columns(pl.col(floats).round(FLOAT_DECIMALS))
    return frame.select(DRIFT_COLUMNS)


def _add_z(rows: list[dict[str, object]]) -> None:
    """`flow_z` entre semanas completas con exceso; `is_drift_week` si > 3.5."""
    scored = [r for r in rows if r["complete_week"] and isinstance(r["js_flow_excess"], float)]
    excess: list[float] = [r["js_flow_excess"] for r in scored]  # pyright: ignore[reportAssignmentType]
    center = median(excess) if excess else 0.0
    for r, z in zip(scored, robust_z(excess, [center] * len(excess)), strict=True):
        r["flow_z"] = z
    for r in rows:
        r.setdefault("flow_z", None)
        z = r["flow_z"]
        r["is_drift_week"] = isinstance(z, float) and z > Z_DRIFT


def drift_rows(drift: pl.DataFrame) -> list[CardRow]:
    complete = drift.filter(pl.col("complete_week"))
    weeks = complete.filter(pl.col("is_drift_week"))
    listed = "; ".join(f"{w.isoformat()} ({n})" for w, n in weeks.select("week", "top_drift_node").iter_rows())
    flow = complete["js_flow"].drop_nulls()
    return [
        CardRow("navigation", "navigation_drift_weeks", float(weeks.height), "weeks",
                listed or f"none of {complete.height} complete weeks has flow_z > {Z_DRIFT}"),
        CardRow("navigation", "median_weekly_flow_divergence",
                round(float(flow.median()), 6) if flow.len() else None,  # pyright: ignore[reportArgumentType]
                "js", f"median js_flow over {complete.height} complete weeks (JS base 2, 0-1)"),
    ]  # fmt: skip
