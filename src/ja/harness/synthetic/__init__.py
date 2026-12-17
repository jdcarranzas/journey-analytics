"""Generador determinista de datos sintéticos con problemas de calidad y efectos plantados (spec 08 §2).

No usa el reloj del sistema: la semilla y la fecha base son parámetros con default fijo.
"""

from __future__ import annotations

import itertools
import json
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

from ja.harness.synthetic.quality import PLACEHOLDERS, plant_quality_problems
from ja.harness.synthetic.rows import COLUMNS, EXTRA_COLUMNS, Rows, sessions_to_rows
from ja.harness.synthetic.simulate import Calendar, Sampler, Session, simulate_journey
from ja.harness.synthetic.specs import JourneySpec, all_specs
from ja.harness.synthetic.truth import planted_effects
from ja.stats import rng_for

# 2: quality.same_second_same_state_rows observable (JA-11, D4); parquet iguales.
# 3: el día faltante descarta sus visitas; deriva de articulos dentro del tope; páginas plantadas validadas (JA-16a).
# 4: costo de volver más fuerte en portada (JA-24a); los otros 3 parquet son iguales.
# 5: efectos del marco de etapas en guia (JA-50, D1); los otros 3 parquet son iguales.
GENERATOR_VERSION = 5
DEFAULT_SEED = 20261210
DEFAULT_BASE_DATE = date(2026, 3, 1)
DEFAULT_DAYS = 153  # 2026-03-01 … 2026-07-31
MISSING_DAY = 72  # 2026-05-12
SPIKE_DAY = 108  # 2026-06-17
JOURNEYS = ("eventos", "portada", "articulos", "guia")

SCHEMA: dict[str, Any] = {
    "visitor_id": pl.String, "visit_id": pl.String, "ts": pl.String, "page_group": pl.String,
    "hit_id": pl.String, "page_counter": pl.Int32, "seconds_on_page": pl.Float64, "visit_number": pl.Int32,
    "channel": pl.String, "device_type": pl.String, "browser_language": pl.String,
    "screen_resolution": pl.String,
}  # fmt: skip


@dataclass(frozen=True)
class SynthOptions:
    seed: int = DEFAULT_SEED
    base_date: date = DEFAULT_BASE_DATE
    n_days: int = DEFAULT_DAYS
    scale: float = 1.0  # factor sobre el número de usuarios (tests rápidos)


def _native_ties(sessions: list[Session]) -> tuple[int, int]:
    same_second = same_second_same_state = 0
    for s in sessions:
        for h in range(1, len(s.hit_offsets)):
            if s.hit_offsets[h] == s.hit_offsets[h - 1]:
                same_second += 1
                same_second_same_state += s.hit_pages[h] == s.hit_pages[h - 1]
    return same_second, same_second_same_state


def _observable_state(page: object) -> str:
    """Página como la ve el Builder antes del tope: sin espacios, vacíos y placeholders → `_MISSING`, sin mayúsculas."""
    text = page.strip() if isinstance(page, str) else ""
    return "_MISSING" if text in ("", *PLACEHOLDERS) else text.lower()


def _observable_ties(rows: Rows, clean_rows: int) -> int:
    """Filas con el mismo nodo y el mismo segundo que la anterior de su sesión **después** de plantar los problemas.

    Cuenta sobre las filas que llegan a `events` (las primeras `clean_rows`: las agregadas son llaves inválidas o
    duplicados) con la sesión = (usuario, sesión) y el orden del Builder (fecha, contador de página, `event_id`).
    No usa el generador aleatorio: los parquet no cambian.
    """
    d = rows.data
    order = sorted(
        range(clean_rows),
        key=lambda i: (
            str(d["visitor_id"][i]),
            str(d["visit_id"][i]),
            str(d["ts"][i]),
            d["page_counter"][i],
            str(d["hit_id"][i]),
        ),
    )
    ties = 0
    for prev, cur in itertools.pairwise(order):
        same_visit = (d["visitor_id"][prev], d["visit_id"][prev]) == (d["visitor_id"][cur], d["visit_id"][cur])
        if same_visit and d["ts"][prev] == d["ts"][cur]:
            ties += _observable_state(d["page_group"][prev]) == _observable_state(d["page_group"][cur])
    return ties


def check_planted_pages(spec: JourneySpec, sessions: list[Session]) -> None:
    """Falla si una página plantada quedaría fuera del tope de nodos (ranking por usuarios, como el Builder)."""
    if spec.node_cap is None:
        return
    users: dict[str, set[int]] = {}
    for s in sessions:
        for page in s.steps:
            users.setdefault(page, set()).add(s.user)
    ranked = sorted(users, key=lambda p: (-len(users[p]), p))
    rank = {p: i + 1 for i, p in enumerate(ranked)}
    outside = [p for p in spec.planted_pages() if rank.get(p, len(ranked) + 1) > spec.node_cap]
    if outside:
        raise ValueError(f"{spec.name}: páginas plantadas fuera del tope de {spec.node_cap} nodos: {outside}")


def _frame(rows: Rows, order: list[int]) -> pl.DataFrame:
    data = {c: [rows.data[c][i] for i in order] for c in COLUMNS}
    return pl.DataFrame(data, schema=SCHEMA)


def generate_journey(spec: JourneySpec, opts: SynthOptions) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Genera el parquet (como DataFrame, filas en orden aleatorio) y su `_truth.json` para un journey."""
    if opts.n_days <= SPIKE_DAY + 7:
        raise ValueError(f"n_days debe ser > {SPIKE_DAY + 7}")
    rng = rng_for(opts.seed, f"synthetic/{spec.name}")
    sampler = Sampler(rng)
    cal = Calendar(opts.base_date, opts.n_days, MISSING_DAY, SPIKE_DAY)
    scaled = replace(spec, n_users=max(50, round(spec.n_users * opts.scale)))
    sessions = simulate_journey(scaled, sampler, cal)
    check_planted_pages(scaled, sessions)
    rows = sessions_to_rows(sessions, sampler, cal)
    clean_rows = len(rows)
    quality = plant_quality_problems(rows, sessions, scaled, rng)
    same_second, same_second_same_state = _native_ties(sessions)
    order = [int(i) for i in rng.permutation(len(rows))]
    frame = _frame(rows, order)
    start_page = spec.start_page
    truth: dict[str, Any] = {
        "journey_id": spec.name,
        "generator_version": GENERATOR_VERSION,
        "seed": opts.seed,
        "base_date": opts.base_date.isoformat(),
        "n_days": opts.n_days,
        "scale": opts.scale,
        "rows": frame.height,
        "clean": {
            "rows": clean_rows,
            "sessions": len(sessions),
            "users": len({s.user for s in sessions}),
            "sessions_without_start_node": (
                sum(start_page not in s.steps for s in sessions) if start_page is not None else 0
            ),
            "same_second_rows": same_second,
            "same_second_same_state_rows": same_second_same_state,
        },
        "quality": {
            **quality,
            "same_second_same_state_rows": _observable_ties(rows, clean_rows),
            "extra_columns": list(EXTRA_COLUMNS),
        },
        "effects": planted_effects(scaled, sessions, cal),
    }
    return frame, truth


def write_journey(frame: pl.DataFrame, truth: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    data_path = out_dir / f"{truth['journey_id']}.parquet"
    truth_path = out_dir / f"{truth['journey_id']}_truth.json"
    frame.write_parquet(data_path, compression="zstd", statistics=False)
    text = json.dumps(truth, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    truth_path.write_text(text, encoding="utf-8", newline="\n")
    return data_path, truth_path


def generate_all(out_dir: Path, opts: SynthOptions | None = None, journeys: tuple[str, ...] = JOURNEYS) -> list[Path]:
    opts = opts or SynthOptions()
    written: list[Path] = []
    for spec in all_specs():
        if spec.name in journeys:
            written.extend(write_journey(*generate_journey(spec, opts), out_dir))
    return written
