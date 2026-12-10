"""Problemas de calidad plantados a propósito (spec 08 §2), cada uno con su cantidad exacta."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np

from ja.harness.synthetic.rows import Rows, fmt_ts
from ja.harness.synthetic.simulate import Session
from ja.harness.synthetic.specs import JourneySpec

UNPARSEABLE = ("31/02/2026 25:61", "not a date", "2026-13-45 99:00:00", "ayer por la tarde")
BLANKS: tuple[str | None, ...] = (None, "", "   ")
PLACEHOLDERS = ("Not Available", "(not set)")


def _count(n_rows: int, rate: float, minimum: int = 3) -> int:
    return max(minimum, round(n_rows * rate))


def _modify_nodes(rows: Rows, picks: dict[str, list[int]]) -> None:
    pages = rows.data["page_group"]
    for k, i in enumerate(picks["blank"]):
        pages[i] = BLANKS[k % len(BLANKS)]
    for k, i in enumerate(picks["placeholder"]):
        pages[i] = PLACEHOLDERS[k % len(PLACEHOLDERS)]
    for k, i in enumerate(picks["whitespace"]):
        pages[i] = f"  {rows.clean_page[i]}" if k % 2 == 0 else f"{rows.clean_page[i]}  "
    for k, i in enumerate(picks["case"]):
        pages[i] = rows.clean_page[i].lower() if k % 2 == 0 else rows.clean_page[i].upper()


def _modify_dwell_and_ids(rows: Rows, picks: dict[str, list[int]], rng: np.random.Generator) -> None:
    dwell = rows.data["seconds_on_page"]
    for i in picks["negative_dwell"]:
        dwell[i] = -float(rng.integers(1, 120))
    for i in picks["dwell_over_1_day"]:
        dwell[i] = float(rng.integers(86_401, 400_000))
    ids = rows.data["hit_id"]
    sessions = rows.session_idx
    for i in picks["event_id_repeat"]:
        j = int(rng.integers(0, len(rows)))
        while sessions[j] == sessions[i]:
            j = int(rng.integers(0, len(rows)))
        ids[i] = ids[j]


def _append_bad_keys(rows: Rows, picks: dict[str, list[int]], rng: np.random.Generator) -> None:
    def add(i: int, **changes: Any) -> None:
        values = rows.row(i)
        values.update(changes, hit_id=rows.new_hit_id())
        rows.append(values, -1, rows.clean_page[i])

    for i in picks["null_user"]:
        add(i, visitor_id=None)
    for i in picks["null_session"]:
        add(i, visit_id=None)
    for i in picks["null_timestamp"]:
        add(i, ts=None)
    for k, i in enumerate(picks["unparseable_timestamp"]):
        add(i, ts=UNPARSEABLE[k % len(UNPARSEABLE)])
    future_base = datetime(2027, 1, 1)
    for i in picks["future_timestamp"]:
        add(i, ts=fmt_ts(future_base, int(rng.integers(0, 90 * 86_400))))


def _two_users_one_session(rows: Rows, sessions: list[Session], rng: np.random.Generator) -> dict[str, Any]:
    """Una sesión de otro usuario recibe el mismo `visit_id` que otra: (usuario, sesión) las separa."""
    a = int(rng.integers(0, len(sessions)))
    b = int(rng.integers(0, len(sessions)))
    while sessions[b].user == sessions[a].user:
        b = int(rng.integers(0, len(sessions)))
    first_a = rows.session_idx.index(a)
    visit_a = rows.data["visit_id"][first_a]
    users: list[object] = []
    for i, s_idx in enumerate(rows.session_idx):
        if s_idx == b:
            rows.data["visit_id"][i] = visit_a
            if not users:
                users = [rows.data["visitor_id"][first_a], rows.data["visitor_id"][i]]
    return {"visit_id": visit_a, "users": users}


def plant_quality_problems(
    rows: Rows, sessions: list[Session], spec: JourneySpec, rng: np.random.Generator
) -> dict[str, Any]:
    """Planta todos los problemas sobre filas disjuntas y devuelve la cantidad exacta de cada uno."""
    n = len(rows)
    sizes = {
        "identical_duplicate": _count(n, 0.003),
        "null_user": _count(n, 0.0005),
        "null_session": _count(n, 0.0004),
        "null_timestamp": _count(n, 0.0003),
        "unparseable_timestamp": _count(n, 0.0002),
        "future_timestamp": 12,
        "blank": _count(n, 0.002),
        "placeholder": _count(n, 0.004),
        "whitespace": _count(n, 0.003),
        "case": _count(n, 0.003),
        "negative_dwell": _count(n, 0.0005),
        "dwell_over_1_day": 20,
        "event_id_repeat": _count(n, 0.0002),
    }
    noisy_ok = [i for i in range(n) if rows.clean_page[i] not in spec.protected_from_noise]
    order = [int(i) for i in rng.permutation(n)]
    picks: dict[str, list[int]] = {}
    used: set[int] = set()
    for name in ("blank", "placeholder"):
        pool = [i for i in (noisy_ok[int(k)] for k in rng.permutation(len(noisy_ok))) if i not in used]
        picks[name] = pool[: sizes[name]]
        used.update(picks[name])
    for name, size in sizes.items():
        if name not in picks:
            picks[name] = [i for i in order if i not in used][:size]
            used.update(picks[name])
    _modify_nodes(rows, picks)
    _modify_dwell_and_ids(rows, picks, rng)
    collision = _two_users_one_session(rows, sessions, rng)
    _append_bad_keys(rows, picks, rng)
    for i in picks["identical_duplicate"]:
        rows.append(rows.row(i), rows.session_idx[i], rows.clean_page[i])
    return {
        "identical_duplicate_rows": sizes["identical_duplicate"],
        "null_user_rows": sizes["null_user"],
        "null_session_rows": sizes["null_session"],
        "null_timestamp_rows": sizes["null_timestamp"],
        "unparseable_timestamp_rows": sizes["unparseable_timestamp"],
        "future_timestamp_rows": sizes["future_timestamp"],
        "blank_state_rows": sizes["blank"],
        "placeholder_state_rows": sizes["placeholder"],
        "whitespace_state_rows": sizes["whitespace"],
        "case_variant_rows": sizes["case"],
        "negative_dwell_rows": sizes["negative_dwell"],
        "dwell_over_1_day_rows": sizes["dwell_over_1_day"],
        "event_id_in_multiple_sessions_rows": sizes["event_id_repeat"],
        "sessions_with_multiple_users": [collision],
    }
