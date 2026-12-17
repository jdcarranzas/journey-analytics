"""Verdad plantada de Explore y Friction (spec 08 §2.1): ¿la salida de una corrida recupera lo que plantó el generador?

Lee las tablas de la corrida (`eda_data_card`, `eda_daily`, `eda_navigation_drift`, `node_ranking`) y el
`_truth.json`, y marca cada efecto como:

- `recovered`: la salida lo muestra.
- `masked`: no se puede ver con la config (la deriva apunta a una página que el tope de nodos agrupa en `other_label`).
- `weak`: se ve en la dirección plantada pero sin llegar a la lectura esperada (la página con costo sale
  `friction_small`: costo significativo menor que el mínimo de la spec). No falla, como `masked`.
- `missed`: debería verse y no se ve. Es lo único que hace fallar `just regression`.

Efectos: un conteo de calidad por clave de `_truth.json` → `quality` (la `note` de su chequeo empieza con el mismo
número), el día faltante (`is_missing`), el día con pico (`is_anomalous` con `sessions_z` > 3.5) y la semana de deriva
(`is_drift_week` con `top_drift_node` = la página de origen). Friction (`step_metrics` en `ALL`): la página con costo
sale `friction_reading = friction` y la página sin costo sale `navigation`. Markov: la página que sube la meta
(`goal_booster`) tiene el mayor `p_goal` entre las de contenido. Paths (`path_summary` y `attribution` en `ALL`): la
ruta plantada (`worse_route`) es elegible y `worse` para la meta primaria, o para la primera `return` si no hay
primaria (D7 de la tanda 05); y la página que sube la meta tiene el mayor `removal_effect_per_reach` entre las de
contenido (D1). Marco (`framework_summary` en `ALL`, JA-50): quien entra por una etapa avanzada llega más a la acción
siguiente que quien entra por la primera, y `hybrid` más que `content`, con el IC entero por encima (`weak` si solo
la tasa queda por encima).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

Row = dict[str, Any]
Z = 3.5

# Conteo de `_truth.json` → chequeo de la data card (spec 03 §2). `extra_columns` no es un chequeo de Explore.
TRUTH_TO_CHECK = {
    "null_user_rows": "null_user_pct",
    "null_session_rows": "null_session_pct",
    "null_timestamp_rows": "null_timestamp_pct",
    "unparseable_timestamp_rows": "unparseable_timestamp_pct",
    "future_timestamp_rows": "future_timestamp_pct",
    "blank_state_rows": "null_or_blank_state_pct",
    "placeholder_state_rows": "placeholder_state_hits_pct",
    "whitespace_state_rows": "state_with_whitespace_pct",
    "case_variant_rows": "states_with_case_variants",
    "negative_dwell_rows": "negative_dwell_pct",
    "dwell_over_1_day_rows": "dwell_over_1_day_pct",
    "identical_duplicate_rows": "identical_duplicate_rows_pct",
    "event_id_in_multiple_sessions_rows": "event_id_in_multiple_sessions_pct",
    "same_second_same_state_rows": "same_second_same_state_rows_pct",
    "sessions_with_multiple_users": "sessions_with_multiple_users_pct",
}


@dataclass(frozen=True)
class Effect:
    effect: str
    status: str
    detail: str


def _rows(tables: Path, name: str) -> list[Row]:
    import polars as pl

    path = tables / f"{name}.parquet"
    return pl.read_parquet(path).to_dicts() if path.is_file() else []


def quality_effects(truth: Row, card: dict[str, Row]) -> list[Effect]:
    out: list[Effect] = []
    for key, check in TRUTH_TO_CHECK.items():
        planted: int | list[Row] = truth["quality"][key]
        want = len(planted) if isinstance(planted, list) else int(planted)
        note = card.get(check, {}).get("note") or ""
        ok = note.startswith(f"{want} ")
        out.append(Effect(f"quality.{key}", "recovered" if ok else "missed", f"{check}: planted {want}, card '{note}'"))
    return out


def calendar_effects(effects: dict[str, Row], daily: dict[str, Row]) -> list[Effect]:
    out: list[Effect] = []
    missing = effects["missing_day"]["date"]
    row = daily.get(missing, {})
    out.append(Effect("missing_day", "recovered" if row.get("is_missing") else "missed", f"{missing}"))
    spike = effects["spike_day"]["date"]
    row = daily.get(spike, {})
    z = row.get("sessions_z")
    ok = bool(row.get("is_anomalous")) and z is not None and z > Z
    out.append(Effect("spike_day", "recovered" if ok else "missed", f"{spike}: sessions_z {z}"))
    return out


def drift_effect(effect: Row, drift: dict[str, Row], ranking: list[Row]) -> Effect:
    week = effect["week_start"]
    row = drift.get(week, {})
    got = (row.get("is_drift_week"), row.get("top_drift_node"))
    detail = f"{week} {effect['src']} -> {effect['dst']}: is_drift_week {got[0]}, top_drift_node {got[1]}"
    if got == (True, effect["src"]):
        return Effect("drift_week", "recovered", detail)
    capped = any(r["node"] == effect["dst"] and not r["kept"] for r in ranking)
    if capped:
        return Effect("drift_week", "masked", f"{detail}; '{effect['dst']}' is outside the node cap")
    return Effect("drift_week", "missed", detail)


def friction_effects(effects: dict[str, Row], steps: dict[str, Row]) -> list[Effect]:
    out: list[Effect] = []
    for effect, want in (("friction_with_cost", "friction"), ("backtrack_without_cost", "navigation")):
        if effect not in effects:
            continue
        page = effects[effect]["page"]
        got = steps.get(page, {}).get("friction_reading")
        weak = effect == "friction_with_cost" and got == "friction_small"
        status = "recovered" if got == want else "weak" if weak else "missed"
        out.append(Effect(effect, status, f"{page}: friction_reading {got} (expected {want})"))
    return out


def booster_effect(effect: Row, steps: dict[str, Row]) -> Effect:
    """La página que sube la meta tiene el mayor `p_goal` entre las de contenido (D9 de la tanda 04)."""
    page = effect["page"]
    content = {s: r["p_goal"] for s, r in steps.items() if not r["is_structural"] and r["p_goal"] is not None}
    top = max(sorted(content), key=content.__getitem__, default=None)
    got = content.get(page)
    detail = f"{page}: p_goal {got}, highest content page {top} ({content.get(top or '')})"
    return Effect("goal_booster", "recovered" if top == page else "missed", detail)


def worse_route_effect(effect: Row, goal: str | None, summary: dict[tuple[str, str], Row]) -> Effect:
    """La fila exacta de la ruta plantada es elegible y `worse` (D7 de la tanda 05)."""
    key = " › ".join(effect["route"])
    row = summary.get((goal or "", key), {})
    got = (row.get("eligible"), row.get("efficiency_tier"))
    detail = f"{goal} · {key}: eligible {got[0]}, efficiency_tier {got[1]}, sessions {row.get('sessions')}"
    return Effect("worse_route", "recovered" if got == (True, "worse") else "missed", detail)


def booster_credit_effect(effect: Row, credit: dict[str, Row]) -> Effect:
    """La página que sube la meta tiene el mayor `removal_effect_per_reach` entre las de contenido (D1, tanda 05)."""
    page = effect["page"]
    content = {s: r["removal_effect_per_reach"] for s, r in credit.items() if r["is_content"]}
    top = max(sorted(content), key=content.__getitem__, default=None)
    detail = (
        f"{page}: removal_effect_per_reach {content.get(page)}, highest content page {top} ({content.get(top or '')})"
    )
    return Effect("goal_booster_credit", "recovered" if top == page else "missed", detail)


def framework_effects(effects: dict[str, Row], config: Row, summary: dict[tuple[str, str], Row]) -> list[Effect]:
    """Marco (JA-50, `framework_summary` en `ALL`): el IC de la categoría plantada queda entero sobre el de la base."""
    fw: Row = config.get("framework") or {}
    stages: dict[str, list[str]] = fw.get("stages") or {}
    stage_of = {node: stage for stage, nodes in stages.items() for node in nodes}
    pairs: list[tuple[str, str, str, str]] = []  # (efecto, vista, alta, base)
    if "framework_entry" in effects:
        e = effects["framework_entry"]
        pairs.append(("framework_entry", "next_action_by_entry_stage", stage_of.get(e["pages"][0], "?"),
                      stage_of.get(e["baseline_page"], "?")))  # fmt: skip
    if "framework_hybrid" in effects:
        pairs.append(("framework_hybrid", "next_action_by_assist_mode", "hybrid", "content"))
    out: list[Effect] = []
    for effect, view, high, base in pairs:
        hi, lo = summary.get((view, high)), summary.get((view, base))
        if hi is None or lo is None or hi["share"] is None or lo["share"] is None:
            out.append(Effect(effect, "missed", f"{view}: falta {high} o {base}"))
            continue
        detail = (f"{view}: {high} {hi['share']:.3f} [{hi['ci_low']:.3f}–{hi['ci_high']:.3f}] vs {base} "
                  f"{lo['share']:.3f} [{lo['ci_low']:.3f}–{lo['ci_high']:.3f}]")  # fmt: skip
        status = "recovered" if hi["ci_low"] > lo["ci_high"] else "weak" if hi["share"] > lo["share"] else "missed"
        out.append(Effect(effect, status, detail))
    return out


def paths_goal(config: Row) -> str | None:
    """La meta de la ruta plantada: la primaria, o la primera `return` si no hay."""
    goals: list[Row] = config.get("goals") or []
    primary = next((g["name"] for g in goals if g.get("primary") and g["type"] == "reaches_node"), None)
    return primary or next((g["name"] for g in goals if g["type"] == "return"), None)


def truth_effects(run_dir: str | Path, truth_file: str | Path | None = None) -> list[Effect]:
    run_dir = Path(run_dir)
    info = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    source = Path(info["config"]["source"]["path"])
    truth_path = Path(truth_file) if truth_file else source.with_name(f"{source.stem}_truth.json")
    truth = json.loads(truth_path.read_text(encoding="utf-8"))
    tables = run_dir / "tables"
    card = {r["check"]: r for r in _rows(tables, "eda_data_card")}
    daily = {r["date"].isoformat(): r for r in _rows(tables, "eda_daily")}
    drift = {r["week"].isoformat(): r for r in _rows(tables, "eda_navigation_drift")}
    effects = {e["id"]: e for e in truth["effects"]}
    out = quality_effects(truth, card) + calendar_effects(effects, daily)
    if "drift_week" in effects:
        out.append(drift_effect(effects["drift_week"], drift, _rows(tables, "node_ranking")))
    steps = {r["state"]: r for r in _rows(tables, "step_metrics") if r["segment"] == "ALL"}
    out += friction_effects(effects, steps)
    if "goal_booster" in effects:
        out.append(booster_effect(effects["goal_booster"], steps))
    goal = paths_goal(info["config"])
    if "worse_route" in effects:
        summary = {(r["goal"], r["path_key"]): r for r in _rows(tables, "path_summary") if r["segment"] == "ALL"}
        out.append(worse_route_effect(effects["worse_route"], goal, summary))
    if "goal_booster" in effects:
        rows = _rows(tables, "attribution")
        credit = {r["state"]: r for r in rows if r["segment"] == "ALL" and r["goal"] == goal}
        out.append(booster_credit_effect(effects["goal_booster"], credit))
    if "framework_entry" in effects or "framework_hybrid" in effects:
        rows = _rows(tables, "framework_summary")
        summary = {(r["view"], r["category"]): r for r in rows if r["segment"] == "ALL"}
        out += framework_effects(effects, info["config"], summary)
    return out


def verify_truth(run_dir: str | Path, truth_file: str | Path | None = None) -> tuple[bool, list[str], list[Effect]]:
    """Reporte por efecto; `ok` es falso si alguno sale `missed`."""
    effects = truth_effects(run_dir, truth_file)
    counts = {s: sum(e.status == s for e in effects) for s in ("recovered", "masked", "weak", "missed")}
    lines = [f"{e.status:<9} {e.effect:<45} {e.detail}" for e in effects]
    lines.append(f"RESULT: {counts['recovered']}/{len(effects)} recovered · {counts['masked']} masked · "
                 f"{counts['weak']} weak · {counts['missed']} missed")  # fmt: skip
    return counts["missed"] == 0, lines, effects
