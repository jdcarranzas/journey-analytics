import json
from datetime import datetime
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from ja.builder import BuilderCheckError, build
from ja.builder.checks import run_builder_checks
from ja.config import load_config
from tests.builder.helpers import NOW, hit, make_journey

ROOT = Path(__file__).parents[2]


def session_hits(user: str, session: str, day: str, pages: list[str], ch: str | None = None) -> list[dict[str, Any]]:
    """Un hit cada 10 s a partir de las 10:00 del día dado."""
    return [
        hit(user, session, f"{day} 10:{i // 6:02d}:{(i % 6) * 10:02d}", page, f"{user}-{session}-{i}", pc=i + 1, ch=ch)
        for i, page in enumerate(pages)
    ]


def row(frame: pl.DataFrame, user: str, session: str) -> dict[str, Any]:
    rows = frame.filter((pl.col("user_id") == user) & (pl.col("session_id") == session)).to_dicts()
    assert len(rows) == 1
    return rows[0]


def test_runs_collapse_revisit_and_pingpong(tmp_path: Path) -> None:
    hits = session_hits("a", "1", "2026-07-01", ["A", "A", "B", "A", "C"])
    result = build(make_journey(tmp_path, hits), NOW)
    runs = result.runs.sort("run_idx")
    assert runs["state"].to_list() == ["A", "B", "A", "C"]
    assert runs["hits_in_run"].to_list() == [2, 1, 1, 1]
    assert runs["dwell_run"].to_list() == [20.0, 10.0, 10.0, None]
    assert runs["prev_run_state"].to_list() == ["Start", "A", "B", "A"]
    assert runs["is_revisit"].to_list() == [False, False, True, False]
    assert runs["is_pingpong"].to_list() == [False, False, True, False]
    assert runs["is_exit_run"].to_list() == [False, False, False, True]
    s = row(result.sessions, "a", "1")
    assert (s["n_steps"], s["n_hits"], s["n_distinct_states"], s["n_revisits"], s["n_pingpong"]) == (4, 5, 3, 1, 1)
    assert s["path"] == ["A", "B", "A", "C"]
    assert s["path_str"] == "A › B › A › C"
    assert (s["entry_state"], s["exit_state"], s["is_single_step"], s["total_dwell_secs"]) == ("A", "C", False, 40.0)
    assert (s["start_step"], s["pre_start_node"], s["steps_before_start"]) == (1, None, 0)


def test_start_at_trims_steps_but_visit_keeps_history(tmp_path: Path) -> None:
    hits = session_hits("a", "1", "2026-07-01", ["X", "Y", "Inicio", "B", "Inicio"])
    hits += session_hits("a", "2", "2026-07-02", ["X", "B"])  # nunca toca el inicio
    hits += session_hits("a", "3", "2026-07-03", ["Inicio"])
    result = build(make_journey(tmp_path, hits, sessions={"start_at": ["Inicio"]}), NOW)
    sessions = result.sessions
    assert sessions["session_id"].to_list() == ["1", "3"]
    first = row(sessions, "a", "1")
    assert first["path"] == ["Inicio", "B", "Inicio"]
    assert (first["start_step"], first["pre_start_node"], first["steps_before_start"]) == (3, "Y", 2)
    assert first["n_hits"] == 3
    assert result.runs.filter(pl.col("session_id") == "1")["run_idx"].to_list() == [1, 2, 3]
    assert result.runs.filter(pl.col("session_id") == "1")["prev_run_state"].to_list()[0] == "Start"
    third = row(sessions, "a", "3")
    assert third["session_rank"] == 3  # la sesión 2 cuenta en la historia
    assert first["days_to_next_session"] == pytest.approx((86_400 - 40) / 86_400)


def test_visit_type(tmp_path: Path) -> None:
    hits = session_hits("a", "1", "2026-03-01", ["A"])  # inicio de datos
    hits += session_hits("a", "2", "2026-05-01", ["A"])
    hits += session_hits("b", "1", "2026-03-20", ["A"])  # dentro de los primeros 30 días → unknown
    hits += session_hits("c", "1", "2026-04-15", ["A"])
    hits += session_hits("c", "2", "2026-04-16", ["A"])
    sessions = build(make_journey(tmp_path, hits), NOW).sessions
    types = {(r["user_id"], r["session_id"]): r["visit_type"] for r in sessions.to_dicts()}
    assert types == {
        ("a", "1"): "unknown",
        ("a", "2"): "returning",
        ("b", "1"): "unknown",
        ("c", "1"): "new",
        ("c", "2"): "returning",
    }


def test_returns_with_censoring(tmp_path: Path) -> None:
    hits = session_hits("a", "1", "2026-06-01", ["A"])
    hits += session_hits("a", "2", "2026-06-10", ["A"])  # 9 días después
    hits += session_hits("b", "1", "2026-06-25", ["A"])  # 6 días antes del fin
    hits += session_hits("z", "1", "2026-07-01", ["A"])  # fija el fin de datos
    sessions = build(make_journey(tmp_path, hits), NOW).sessions
    a1, a2, b1 = row(sessions, "a", "1"), row(sessions, "a", "2"), row(sessions, "b", "1")
    assert (a1["returned_7d"], a1["returned_14d"], a1["returned_30d"]) == (0, 1, 1)  # justo 30 días: no censurada
    assert (a2["returned_7d"], a2["returned_14d"], a2["returned_30d"]) == (0, 0, None)
    assert (b1["returned_7d"], b1["returned_14d"], b1["returned_30d"]) == (None, None, None)
    assert a1["days_to_next_session"] == pytest.approx(9.0)
    assert a2["days_since_prev_session"] == pytest.approx(9.0)


def test_directed_return_to_and_via(tmp_path: Path) -> None:
    hits = session_hits("a", "1", "2026-06-01", ["B"], ch="Paid")
    hits += session_hits("a", "2", "2026-06-03", ["Inicio", "B"], ch="Organic")
    hits += session_hits("a", "3", "2026-06-05", ["B"], ch="Organic")
    hits += session_hits("z", "1", "2026-07-31", ["A"])
    goal = {"name": "back", "label": "Vuelve", "type": "return", "days": 7, "to": ["Inicio"]}
    goal["via"] = {"segment": "channel", "value": "Organic"}
    sessions = build(make_journey(tmp_path, hits, goals=[goal]), NOW).sessions
    assert row(sessions, "a", "1")["returned__back"] == 1
    assert row(sessions, "a", "2")["returned__back"] == 0  # la siguiente no toca "Inicio"
    assert row(sessions, "a", "3")["returned__back"] == 0


def test_reaches_node_goals(tmp_path: Path) -> None:
    hits = session_hits("a", "1", "2026-07-01", ["A", "Paso 1", "Hecho", "A"])
    hits += session_hits("b", "1", "2026-07-01", ["A", "Paso 1"])
    hits += session_hits("c", "1", "2026-07-01", ["A"])
    goal = {
        "name": "signup",
        "label": "Alta",
        "type": "reaches_node",
        "primary": True,
        "nodes": ["Hecho"],
        "attempt_nodes": ["Paso 1"],
    }
    journey = make_journey(tmp_path, hits, goals=[goal], sessions={"node_flags": {"saw_a": ["A"]}})
    sessions = build(journey, NOW).sessions
    got = [
        (r["outcome__signup"], r["outcome__signup__step"], r["attempted__signup"], r["achieved_primary_goal"])
        for r in sessions.sort("user_id").to_dicts()
    ]
    assert got == [(1, 3, 0, 1), (0, None, 1, 0), (0, None, 0, 0)]
    assert sessions.sort("user_id")["attempted"].to_list() == [0, 1, 0]
    assert sessions["saw_a"].to_list() == [1, 1, 1]


def test_segments_first_non_null_top_and_unknown(tmp_path: Path) -> None:
    hits: list[dict[str, Any]] = []
    for i, ch in enumerate(["X"] * 3 + ["Y"] * 2 + ["Z"]):
        hits += session_hits(f"u{i}", "1", "2026-07-01", ["A"], ch=ch)
    late = session_hits("w", "1", "2026-07-01", ["A", "B"])
    late[1]["ch"] = "Y"
    hits += late + session_hits("v", "1", "2026-07-01", ["A"])
    sessions = build(make_journey(tmp_path, hits, segments={"channel": "ch", "max_values": 2}), NOW).sessions
    values = {r["user_id"]: r["channel"] for r in sessions.to_dicts()}
    assert values["u0"] == "X" and values["u3"] == "Y" and values["u5"] == "Other"
    assert values["w"] == "Y"
    assert values["v"] == "unknown"


def test_window_keeps_sessions_starting_in_last_days(tmp_path: Path) -> None:
    hits = session_hits("a", "1", "2026-07-01", ["A"]) + session_hits("a", "2", "2026-07-25", ["A"])
    hits += session_hits("b", "1", "2026-07-31", ["A"])
    result = build(make_journey(tmp_path, hits), NOW)
    assert result.window_sessions(7)["session_id"].to_list() == ["2", "1"] or set(
        map(tuple, result.window_sessions(7).select("user_id", "session_id").rows())
    ) == {("a", "2"), ("b", "1")}
    assert result.window_sessions(None).height == 3
    assert result.context.data_end == datetime(2026, 7, 31, 10, 0)


def test_checks_fail_when_tables_disagree(tmp_path: Path) -> None:
    result = build(make_journey(tmp_path, session_hits("a", "1", "2026-07-01", ["A", "B"])), NOW)
    bad_sessions = result.sessions.with_columns(pl.lit(9, dtype=pl.Int64).alias("n_steps"))
    with pytest.raises(BuilderCheckError, match="n_steps distinto"):
        run_builder_checks(result.events, result.runs, bad_sessions, result.sessions, result.context, ["channel"])
    duplicated = pl.concat([result.sessions, result.sessions])
    with pytest.raises(BuilderCheckError, match="repetidas"):
        run_builder_checks(result.events, result.runs, duplicated, result.sessions, result.context, ["channel"])
    censored_wrong = result.sessions.with_columns(pl.lit(1, dtype=pl.Int8).alias("returned_30d"))
    with pytest.raises(BuilderCheckError, match="6\\."):
        run_builder_checks(result.events, result.runs, result.sessions, censored_wrong, result.context, ["channel"])


@pytest.mark.parametrize("journey", ["eventos", "portada", "articulos", "guia"])
def test_synthetic_journeys_pass_internal_checks(journey: str) -> None:
    config = load_config(ROOT / "configs" / f"{journey}.json")
    result = build(config, datetime(2026, 7, 31, 23, 59, 59))
    truth = json.loads((ROOT / "harness" / "synthetic" / f"{journey}_truth.json").read_text(encoding="utf-8"))
    if journey != "portada":  # portada recorta por `start_at`: el Builder no tiene todas las visitas
        assert result.sessions.height == truth["clean"]["sessions"]
    assert result.window_sessions(config.config.analysis.window_days).height < result.sessions.height
