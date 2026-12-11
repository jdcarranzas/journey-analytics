"""Sesiones y usuarios (JA-12): perfiles, `hits_pre_funnel`, tasas de meta y journeys sin meta."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import polars as pl
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ja.config import Journey, load_config
from ja.explore.profiles import (
    SESSION_PROFILE_COLUMNS,
    USER_PROFILE_COLUMNS,
    build_session_profile,
    build_user_profile,
    funnel_nodes,
    goal_rows,
)
from tests.explore.conftest import JOURNEYS, Explored

START = datetime(2026, 7, 1)
END = datetime(2026, 7, 31, 23)


@pytest.fixture(scope="module")
def eventos() -> Journey:
    return load_config("configs/eventos.json")


def sessions_frame(rows: list[dict[str, Any]]) -> pl.DataFrame:
    """Sesiones mínimas con las columnas que usan los perfiles."""
    full = [
        {
            "journey_id": "eventos", "session_start": START, "n_distinct_states": 1, "duration_secs": 0.0,
            "visit_type": "new", "entry_state": "A", "exit_state": "A", "channel": "Direct", "device": "Mobile",
            "is_single_step": r.get("n_steps", 1) == 1, "n_steps": 1, "n_hits": 1, "attempted": 0, **r,
        }
        for r in rows
    ]  # fmt: skip
    return pl.DataFrame(full).with_columns(
        pl.col("achieved_primary_goal").cast(pl.Int8), pl.col("attempted").cast(pl.Int8)
    )


def runs_frame(paths: dict[tuple[str, str], list[tuple[str, int]]]) -> pl.DataFrame:
    rows = [
        {"user_id": u, "session_id": s, "run_idx": i + 1, "state": state, "hits_in_run": hits}
        for (u, s), path in paths.items()
        for i, (state, hits) in enumerate(path)
    ]
    return pl.DataFrame(rows)


def events_for(users: list[str], first_seen: datetime) -> pl.DataFrame:
    return pl.DataFrame({"user_id": users, "ts": [first_seen] * len(users)})


def test_funnel_nodes(eventos: Journey) -> None:
    assert funnel_nodes(eventos) == ["Confirmación", "Formulario paso 1", "Formulario paso 2", "Muro de login"]
    assert funnel_nodes(load_config("configs/portada.json")) == []


def test_session_profile_by_hand(eventos: Journey) -> None:
    sessions = sessions_frame(
        [
            {"user_id": "a", "session_id": "1", "achieved_primary_goal": 1, "n_hits": 5},
            {"user_id": "a", "session_id": "2", "achieved_primary_goal": 0, "attempted": 1, "n_hits": 3},
            {"user_id": "b", "session_id": "3", "achieved_primary_goal": 0, "n_hits": 2},
        ]
    )
    runs = runs_frame(
        {
            # 2 + 1 hits antes del formulario; el formulario y la confirmación no cuentan.
            ("a", "1"): [("Portada", 2), ("Detalle", 1), ("Formulario paso 1", 1), ("Confirmación", 1)],
            ("a", "2"): [("Muro de login", 2), ("Formulario paso 1", 1)],  # el embudo empieza en el primer paso
            ("b", "3"): [("Portada", 1), ("Detalle", 1)],  # no llega al embudo: todos sus hits
        }
    )
    profile = build_session_profile(sessions, runs, eventos)
    assert profile.columns == [*SESSION_PROFILE_COLUMNS, "channel", "device"]
    assert profile["goal_status"].to_list() == ["achieved", "attempted", "not_achieved"]
    assert profile["hits_pre_funnel"].to_list() == [3, 0, 2]

    users = build_user_profile(profile, events_for(["a", "b"], START - timedelta(days=40)), END, "eventos")
    assert users.columns == USER_PROFILE_COLUMNS
    assert users["sessions"].to_list() == [2, 1]
    assert users["sessions_with_goal"].to_list() == [1, 0]
    assert users["achieved_goal"].to_list() == [True, False]
    assert users["is_observable"].to_list() == [True, True]


def test_observable_user_cutoff(eventos: Journey) -> None:
    sessions = sessions_frame([{"user_id": "a", "session_id": "1", "achieved_primary_goal": 0}])
    profile = build_session_profile(sessions, runs_frame({("a", "1"): [("Portada", 1)]}), eventos)
    exactly = build_user_profile(profile, events_for(["a"], END - timedelta(days=30)), END, "eventos")
    late = build_user_profile(profile, events_for(["a"], END - timedelta(days=29)), END, "eventos")
    assert exactly["is_observable"].item() is True and late["is_observable"].item() is False


def _rates(eventos: Journey, outcomes: list[list[int]]) -> tuple[float, float, float]:
    rows = [
        {"user_id": f"u{u}", "session_id": f"s{u}-{k}", "achieved_primary_goal": hit, "attempted": 0}
        for u, sessions in enumerate(outcomes)
        for k, hit in enumerate(sessions)
    ]
    sessions = sessions_frame(rows)
    runs = runs_frame({(r["user_id"], r["session_id"]): [("Formulario paso 1", 1)] for r in rows})
    profile = build_session_profile(sessions, runs, eventos)
    users = build_user_profile(profile, events_for([f"u{u}" for u in range(len(outcomes))], START), END, "eventos")
    card = {r.check: r.value for r in goal_rows(profile, users, runs, eventos)}
    per_user = sum(sum(s) / len(s) for s in outcomes) / len(outcomes)
    return card["session_goal_rate_pct"] or 0.0, card["user_goal_rate_pct"] or 0.0, 100 * per_user


@settings(max_examples=40, deadline=None)
@given(st.lists(st.lists(st.integers(0, 1), min_size=1, max_size=4), min_size=1, max_size=6))
def test_user_goal_rate_is_at_least_the_mean_per_user_session_rate(outcomes: list[list[int]]) -> None:
    # Teorema: haber logrado la meta alguna vez (0/1) ≥ la fracción de sesiones con meta de ese usuario.
    eventos = load_config("configs/eventos.json")
    session_rate, user_rate, per_user = _rates(eventos, outcomes)
    assert user_rate >= round(per_user, 4) - 1e-9
    if all(len(s) == 1 for s in outcomes):
        assert user_rate == session_rate  # una sesión por usuario: las dos tasas coinciden


def test_user_goal_rate_can_be_lower_than_session_rate(eventos: Journey) -> None:
    # Contraejemplo de "siempre es mayor" (spec 03 §3): A logra en sus 3 sesiones, B no logra en su única sesión.
    session_rate, user_rate, _ = _rates(eventos, [[1, 1, 1], [0]])
    assert (session_rate, user_rate) == (75.0, 50.0)


def test_eventos_rates_and_goal_without_attempt(explored: dict[str, Explored]) -> None:
    card = {r["check"]: r for r in explored["eventos"].explore.eda_data_card.to_dicts()}
    assert card["user_goal_rate_pct"]["value"] >= card["session_goal_rate_pct"]["value"]
    assert card["goal_without_attempt_pct"]["value"] is not None
    profile = explored["eventos"].explore.eda_session_profile
    achieved = int((profile["goal_status"] == "achieved").sum())
    assert card["session_goal_rate_pct"]["note"] == f"{achieved} of {profile.height} window sessions"


@pytest.mark.parametrize("name", JOURNEYS)
def test_profiles_match_window_sessions(explored: dict[str, Explored], name: str) -> None:
    item = explored[name]
    window = item.build.window_sessions(item.journey.config.analysis.window_days)
    profile, users = item.explore.eda_session_profile, item.explore.eda_user_profile
    assert profile.height == window.height
    assert users.height == window["user_id"].n_unique()
    assert int(users["sessions"].sum()) == profile.height
    card = {r["check"]: r for r in item.explore.eda_data_card.to_dicts()}
    for check in (
        "single_step_sessions_pct",
        "median_hits_per_session",
        "p90_sessions_per_user",
        "users_observable_pct",
    ):
        assert card[check]["status"] == "info" and card[check]["value"] is not None


@pytest.mark.parametrize("name", ["portada", "articulos", "guia"])
def test_journeys_without_goal_have_null_goal_columns(explored: dict[str, Explored], name: str) -> None:
    explore = explored[name].explore
    for column in ("achieved_goal", "attempted_goal", "goal_status", "hits_pre_funnel"):
        assert explore.eda_session_profile[column].null_count() == explore.eda_session_profile.height
    assert explore.eda_user_profile["achieved_goal"].null_count() == explore.eda_user_profile.height
    assert not explore.eda_data_card.filter(pl.col("section") == "goal").height
