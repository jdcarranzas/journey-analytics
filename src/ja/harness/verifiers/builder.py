"""Verificador independiente del Builder (spec 08 §4.1).

Segunda implementación, lo más simple posible, en Python puro: sin Polars ni código de `ja.builder`. Recibe las filas de
`events` (listas de dicts) y la config efectiva de `run.json` (dict), y recalcula el orden y los derivados de `events`,
`runs` y `sessions` desde la definición de spec 01 §3–§5.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any

Row = dict[str, Any]
Key = tuple[str, str]

START = "Start"
SEPARATOR = " › "
RETURN_DAYS = (7, 14, 30)
UNKNOWN_DAYS = 30
DAY = 86_400.0


def _order_key(hit: Row) -> tuple[Any, ...]:
    """timestamp → `order_tiebreak` (nulos al final) → `event_id`; `hit_idx` en el empate total (fila de origen)."""
    tiebreak = hit["order_tiebreak"]
    return (hit["ts"], tiebreak is None, tiebreak or 0, hit["hit_id"] or "", hit["hit_idx"])


def group_hits(events: list[Row]) -> dict[Key, list[Row]]:
    """Hits por (usuario, sesión), en el orden de la spec."""
    sessions: dict[Key, list[Row]] = defaultdict(list)
    for hit in events:
        sessions[(hit["user_id"], hit["session_id"])].append(hit)
    return {key: sorted(hits, key=_order_key) for key, hits in sessions.items()}


def expected_events(hits_by_session: dict[Key, list[Row]]) -> dict[tuple[str, str, int], Row]:
    """`hit_idx`, vecinos, `secs_to_next` (respaldo: `dwell` ≥ 0), `is_entry`, `same_ts_as_prev`."""
    out: dict[tuple[str, str, int], Row] = {}
    for (user, session), hits in hits_by_session.items():
        for i, hit in enumerate(hits):
            prev = hits[i - 1] if i > 0 else None
            nxt = hits[i + 1] if i + 1 < len(hits) else None
            dwell = hit["dwell_reported"]
            if nxt is not None:
                secs = (nxt["ts"] - hit["ts"]).total_seconds()
            else:
                secs = dwell if dwell is not None and dwell >= 0 else None
            out[(user, session, i + 1)] = {
                "hit_id": hit["hit_id"],
                "prev_state": prev["state"] if prev else None,
                "next_state": nxt["state"] if nxt else None,
                "secs_to_next": secs,
                "is_entry": i == 0,
                "same_ts_as_prev": prev is not None and prev["ts"] == hit["ts"],
            }
    return out


def _sum_or_none(values: list[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return sum(present) if present else None


def collapse(hits: list[Row], secs: list[float | None]) -> list[Row]:
    """Rachas de hits consecutivos en el mismo nodo (visita completa)."""
    runs: list[Row] = []
    for hit, sec in zip(hits, secs, strict=True):
        if runs and runs[-1]["state"] == hit["state"]:
            runs[-1]["hits_in_run"] += 1
            runs[-1]["_secs"].append(sec)
        else:
            runs.append({"state": hit["state"], "run_start_ts": hit["ts"], "hits_in_run": 1, "_secs": [sec]})
    return runs


def trim_to_start(full: list[Row], start_at: list[str]) -> tuple[int, str | None] | None:
    """(`start_step`, `pre_start_node`); None si la sesión nunca toca un nodo de inicio."""
    if not start_at:
        return 1, None
    for i, run in enumerate(full):
        if run["state"] in start_at:
            return i + 1, full[i - 1]["state"] if i > 0 else None
    return None


def journey_runs(full: list[Row], start_step: int) -> list[Row]:
    """Pasos desde el inicio: `run_idx`, salida, paso anterior, revisita y ping-pong."""
    trimmed = full[start_step - 1 :]
    seen: set[str] = set()
    runs: list[Row] = []
    for i, run in enumerate(trimmed):
        runs.append(
            {
                "run_idx": i + 1,
                "state": run["state"],
                "run_start_ts": run["run_start_ts"],
                "hits_in_run": run["hits_in_run"],
                "dwell_run": _sum_or_none(run["_secs"]),
                "is_exit_run": i == len(trimmed) - 1,
                "prev_run_state": trimmed[i - 1]["state"] if i > 0 else START,
                "is_revisit": run["state"] in seen,
                "is_pingpong": i >= 2 and trimmed[i - 2]["state"] == run["state"],
            }
        )
        seen.add(run["state"])
    return runs


def first_values(hits: list[Row], segments: list[str]) -> dict[str, Any]:
    return {s: next((h[s] for h in hits if h[s] is not None), None) for s in segments}


def visit_rows(hits_by_session: dict[Key, list[Row]], config: Row, in_journey: set[Key]) -> dict[Key, Row]:
    """Visita completa: rango, tipo de visita, días entre sesiones, retornos con censura y segmentos."""
    all_ts = [h["ts"] for hits in hits_by_session.values() for h in hits]
    data_start, data_end = min(all_ts), max(all_ts)
    segments = [s for s in config["segments"] if s != "max_values"]
    visits: dict[Key, Row] = {}
    for key, hits in hits_by_session.items():
        visits[key] = {
            "session_start": min(h["ts"] for h in hits),
            "session_end": max(h["ts"] for h in hits),
            "_states": {h["state"] for h in hits},
            "_raw": first_values(hits, segments),
        }
    by_user: dict[str, list[Key]] = defaultdict(list)
    for key in sorted(visits, key=lambda k: (k[0], visits[k]["session_start"], k[1])):
        by_user[key[0]].append(key)
    for keys in by_user.values():
        for rank, key in enumerate(keys, start=1):
            prev = visits[keys[rank - 2]] if rank > 1 else None
            nxt = visits[keys[rank]] if rank < len(keys) else None
            _fill_visit(visits[key], rank, prev, nxt, data_start, data_end, config)
    _bucket(visits, segments, int(config["segments"].get("max_values", 6)), in_journey)
    return visits


def _fill_visit(
    visit: Row, rank: int, prev: Row | None, nxt: Row | None, data_start: datetime, data_end: datetime, config: Row
) -> None:
    start, end = visit["session_start"], visit["session_end"]
    first_visit = "unknown" if start < data_start + timedelta(days=UNKNOWN_DAYS) else "new"
    visit_type = "returning" if rank > 1 else first_visit
    next_start = nxt["session_start"] if nxt else None
    visit.update(
        session_rank=rank,
        visit_type=visit_type,
        duration_secs=(end - start).total_seconds(),
        days_since_prev_session=(start - prev["session_end"]).total_seconds() / DAY if prev else None,
        next_session_start=next_start,
        days_to_next_session=(next_start - end).total_seconds() / DAY if next_start else None,
    )
    for days in RETURN_DAYS:
        visit[f"returned_{days}d"] = _returned(visit, nxt, days, data_end, None)
    for goal in config["goals"]:
        if goal["type"] == "return":
            visit[f"returned__{goal['name']}"] = _returned(visit, nxt, goal["days"], data_end, goal)


def _returned(visit: Row, nxt: Row | None, days: int, data_end: datetime, goal: Row | None) -> int | None:
    """1 si la siguiente sesión empieza a ≤ `days` días del fin (y cumple `to`/`via`); None si está censurada."""
    end = visit["session_end"]
    if end > data_end - timedelta(days=days):
        return None
    if nxt is None or (nxt["session_start"] - end).total_seconds() > days * DAY:
        return 0
    if goal is not None and goal.get("to") and not set(goal["to"]) & nxt["_states"]:
        return 0
    via = goal.get("via") if goal is not None else None
    if via is not None and nxt["_raw"].get(via["segment"]) != via["value"]:
        return 0
    return 1


def _bucket(visits: dict[Key, Row], segments: list[str], max_values: int, in_journey: set[Key]) -> None:
    """Top `max_values` por sesiones del journey (desempate alfabético); resto `Other`; sin valor `unknown`."""
    for segment in segments:
        counts = Counter(visits[k]["_raw"][segment] for k in in_journey if visits[k]["_raw"][segment] is not None)
        top = {v for v, _ in sorted(counts.items(), key=lambda x: (-x[1], x[0]))[:max_values]}
        for visit in visits.values():
            raw = visit["_raw"][segment]
            visit[segment] = "unknown" if raw is None else raw if raw in top else "Other"


def step_columns(runs: list[Row], config: Row) -> Row:
    """Métricas de pasos, metas `reaches_node` y flags de nodo (pasos desde el inicio)."""
    states = [r["state"] for r in runs]
    row: Row = {
        "n_steps": len(runs),
        "n_distinct_states": len(set(states)),
        "n_revisits": sum(r["is_revisit"] for r in runs),
        "n_pingpong": sum(r["is_pingpong"] for r in runs),
        "n_hits": sum(r["hits_in_run"] for r in runs),
        "total_dwell_secs": _sum_or_none([r["dwell_run"] for r in runs]),
        "is_single_step": len(runs) == 1,
        "path": states,
        "path_str": SEPARATOR.join(states),
        "entry_state": states[0],
        "exit_state": states[-1],
        "achieved_primary_goal": None,
        "attempted": None,
    }
    for goal in config["goals"]:
        if goal["type"] != "reaches_node":
            continue
        steps = [r["run_idx"] for r in runs if r["state"] in goal["nodes"]]
        reached = int(bool(steps))
        attempted = int(not reached and any(s in goal["attempt_nodes"] for s in states))
        row[f"outcome__{goal['name']}"] = reached
        row[f"outcome__{goal['name']}__step"] = min(steps) if steps else None
        row[f"attempted__{goal['name']}"] = attempted
        if goal["primary"]:
            row["achieved_primary_goal"], row["attempted"] = reached, attempted
    for flag, nodes in config["sessions"]["node_flags"].items():
        row[flag] = int(any(s in nodes for s in states))
    return row


def expected_tables(events: list[Row], config: Row) -> tuple[dict[tuple[str, str, int], Row], dict[Key, Row]]:
    """`runs` (llave usuario, sesión, `run_idx`) y `sessions` (llave usuario, sesión) recalculadas."""
    hits_by_session = group_hits(events)
    derived = expected_events(hits_by_session)
    start_at = list(config["sessions"]["start_at"])
    runs: dict[tuple[str, str, int], Row] = {}
    steps: dict[Key, Row] = {}
    for key, hits in hits_by_session.items():
        secs = [derived[(*key, i + 1)]["secs_to_next"] for i in range(len(hits))]
        full = collapse(hits, secs)
        start = trim_to_start(full, start_at)
        if start is None:
            continue
        journey = journey_runs(full, start[0])
        for run in journey:
            runs[(*key, run["run_idx"])] = run
        steps[key] = {
            **step_columns(journey, config),
            "start_step": start[0],
            "pre_start_node": start[1],
            "steps_before_start": start[0] - 1,
        }
    visits = visit_rows(hits_by_session, config, set(steps))
    sessions = {key: {**visits[key], **row} for key, row in steps.items()}
    return runs, sessions
