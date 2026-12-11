"""Conteos de calidad de `<journey>_truth.json` contra lo que el Builder eliminó o marcó (Python puro).

- Eliminado: lo informa `run.json` → `source` (filas leídas, duplicados, usuario/sesión/fecha nulos o inválidos,
  futuro).
- Marcado: se cuenta en `events` (`_MISSING`, espacios, variantes de mayúsculas, `dwell` negativo o > 1 día,
  `event_id` repetido, sesiones con dos usuarios, empates en el mismo segundo) y en `sessions` (las que no tocan un
  nodo de inicio).

`same_second_same_state_rows` no se compara aquí: el conteo observable (`quality.same_second_same_state_rows`, generador
v2) usa el nodo antes del tope, y lo compara el chequeo de Explore (`tests/explore/test_card.py`). `clean.…` es el
conteo antes de plantar los problemas.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

Row = dict[str, Any]

MISSING = "_MISSING"
DAY = 86_400.0

DROPPED = {
    "rows": "rows_read",
    "identical_duplicate_rows": "duplicate_rows_removed",
    "null_user_rows": "null_user_rows",
    "null_session_rows": "null_session_rows",
    "null_timestamp_rows": "null_timestamp_rows",
    "unparseable_timestamp_rows": "unparseable_timestamp_rows",
    "future_timestamp_rows": "future_timestamp_rows",
}


def _case_variants(raws: list[str]) -> int:
    """Filas cuyo valor (sin espacios) difiere de la grafía más frecuente de su nodo (desempate alfabético)."""
    canon: dict[str, str] = {}
    for value, _ in sorted(Counter(raws).items(), key=lambda x: (-x[1], x[0])):
        canon.setdefault(value.lower(), value)
    return sum(1 for r in raws if canon[r.lower()] != r)


def marked_counts(events: list[Row]) -> dict[str, int]:
    raws = [(e["state_raw"] or "").strip() for e in events]
    sessions_by_hit: dict[str, set[str]] = defaultdict(set)
    users_by_session: dict[str, set[str]] = defaultdict(set)
    for e in events:
        sessions_by_hit[e["hit_id"]].add(e["session_id"])
        users_by_session[e["session_id"]].add(e["user_id"])
    dwell = [e["dwell_reported"] for e in events if e["dwell_reported"] is not None]
    return {
        "blank_state_rows": sum(1 for r in raws if r == ""),
        "missing_state_rows": sum(1 for e in events if e["state"] == MISSING),
        "whitespace_state_rows": sum(1 for e, r in zip(events, raws, strict=True) if r and e["state_raw"] != r),
        "case_variant_rows": _case_variants([r for r in raws if r]),
        "negative_dwell_rows": sum(1 for d in dwell if d < 0),
        "dwell_over_1_day_rows": sum(1 for d in dwell if d > DAY),
        "event_id_in_multiple_sessions_rows": sum(len(s) - 1 for s in sessions_by_hit.values()),
        "sessions_with_multiple_users": sum(1 for u in users_by_session.values() if len(u) > 1),
        "same_second_rows": sum(1 for e in events if e["same_ts_as_prev"]),
    }


def truth_problems(truth: Row, source: Row, events: list[Row], journey_sessions: int) -> list[str]:
    """Lista de diferencias (vacía si todo coincide)."""
    quality, clean = truth["quality"], truth["clean"]
    marked = marked_counts(events)
    checks: list[tuple[str, Any, Any]] = [
        (f"source.{ours}", truth["rows"] if name == "rows" else quality[name], source[ours])
        for name, ours in DROPPED.items()
    ]
    checks += [
        (f"events.{name}", quality[name], marked[name])
        for name in (
            "blank_state_rows", "whitespace_state_rows", "case_variant_rows", "negative_dwell_rows",
            "dwell_over_1_day_rows", "event_id_in_multiple_sessions_rows",
        )
    ]  # fmt: skip
    checks += [
        ("events._MISSING", quality["blank_state_rows"] + quality["placeholder_state_rows"],
         marked["missing_state_rows"]),
        ("events.sessions_with_multiple_users", len(quality["sessions_with_multiple_users"]),
         marked["sessions_with_multiple_users"]),
        ("events.rows", clean["rows"], len(events)),
        ("events.sessions", clean["sessions"], len({(e["user_id"], e["session_id"]) for e in events})),
        ("events.users", clean["users"], len({e["user_id"] for e in events})),
        ("events.same_second_rows", clean["same_second_rows"], marked["same_second_rows"]),
        ("sessions.rows", clean["sessions"] - clean["sessions_without_start_node"], journey_sessions),
    ]  # fmt: skip
    return [f"{name}: verdad={want} builder={got}" for name, want, got in checks if want != got]
