from pathlib import Path

import polars as pl

from ja.builder.events import build_events
from ja.builder.source import keep_user, resolve_now
from tests.builder.helpers import NOW, hit, make_journey


def states(events: pl.DataFrame, user: str, session: str) -> list[str]:
    rows = events.filter((pl.col("user_id") == user) & (pl.col("session_id") == session))
    return rows.sort("hit_idx").get_column("state").to_list()


def test_tie_in_same_second_uses_order_tiebreak_before_event_id(tmp_path: Path) -> None:
    hits = [
        hit("a", "1", "2026-07-01 10:00:05", "B", "z1", pc=2),
        hit("a", "1", "2026-07-01 10:00:05", "C", "a9", pc=3),
        hit("a", "1", "2026-07-01 10:00:00", "A", "m5", pc=1),
    ]
    events = build_events(make_journey(tmp_path, hits), NOW).events
    assert states(events, "a", "1") == ["A", "B", "C"]
    assert events.sort("hit_idx").get_column("same_ts_as_prev").to_list() == [False, False, True]
    assert events.sort("hit_idx").get_column("secs_to_next").to_list()[:2] == [5.0, 0.0]


def test_event_id_breaks_tie_without_order_tiebreak(tmp_path: Path) -> None:
    hits = [
        hit("a", "1", "2026-07-01 10:00:05", "B", "id2"),
        hit("a", "1", "2026-07-01 10:00:05", "A", "id1"),
    ]
    events = build_events(make_journey(tmp_path, hits), NOW).events
    assert states(events, "a", "1") == ["A", "B"]


def test_session_with_two_users_is_two_sessions(tmp_path: Path) -> None:
    hits = [
        hit("a", "S", "2026-07-01 10:00:00", "A", "1"),
        hit("b", "S", "2026-07-01 10:00:01", "B", "2"),
        hit("a", "S", "2026-07-01 10:00:10", "C", "3"),
    ]
    events = build_events(make_journey(tmp_path, hits), NOW).events
    assert states(events, "a", "S") == ["A", "C"]
    assert states(events, "b", "S") == ["B"]
    assert events.filter(pl.col("is_entry")).height == 2


def test_case_variants_take_most_frequent_name(tmp_path: Path) -> None:
    hits = [
        hit("a", "1", "2026-07-01 10:00:00", "Detalle", "1"),
        hit("a", "1", "2026-07-01 10:00:10", "  detalle ", "2"),
        hit("b", "2", "2026-07-01 10:00:00", "Detalle", "3"),
        hit("b", "2", "2026-07-01 10:00:09", "DETALLE", "4"),
        hit("c", "3", "2026-07-01 10:00:00", "beta", "5"),
        hit("c", "3", "2026-07-01 10:00:01", "Beta", "6"),
    ]
    events = build_events(make_journey(tmp_path, hits), NOW).events.sort("hit_id")
    assert events.get_column("state").to_list() == ["Detalle"] * 4 + ["Beta"] * 2  # empate → alfabético
    assert events.get_column("state_raw").to_list()[1] == "  detalle "


def test_placeholder_blank_and_null_become_missing(tmp_path: Path) -> None:
    hits = [
        hit("a", "1", "2026-07-01 10:00:00", "not available", "1"),
        hit("a", "1", "2026-07-01 10:00:01", "   ", "2"),
        hit("a", "1", "2026-07-01 10:00:02", None, "3"),
        hit("a", "1", "2026-07-01 10:00:03", "A", "4"),
    ]
    events = build_events(make_journey(tmp_path, hits), NOW).events
    assert states(events, "a", "1") == ["_MISSING", "_MISSING", "_MISSING", "A"]


def test_node_map_keeps_raw_value(tmp_path: Path) -> None:
    hits = [hit("a", "1", "2026-07-01 10:00:00", "Tema: X", "1")]
    journey = make_journey(tmp_path, hits, nodes={"map": {"Tema: X": "Tema"}})
    events = build_events(journey, NOW).events
    assert events.get_column("state").to_list() == ["Tema"]
    assert events.get_column("state_raw").to_list() == ["Tema: X"]


def test_cap_keeps_protected_node_outside_top(tmp_path: Path) -> None:
    hits = [hit(u, u, "2026-07-01 10:00:00", "Popular", f"p{u}") for u in "abc"]
    hits += [hit(u, u, "2026-07-01 10:00:05", "Media", f"m{u}") for u in "ab"]
    hits += [
        hit("a", "a", "2026-07-01 10:00:09", "Rara", "r"),
        hit("b", "b", "2026-07-01 10:00:09", "Meta", "x"),
    ]
    journey = make_journey(
        tmp_path,
        hits,
        nodes={"top_n_by_users": 2, "other_label": "Otras"},
        goals=[{"name": "g", "label": "G", "type": "reaches_node", "primary": True, "nodes": ["Meta"]}],
    )
    result = build_events(journey, NOW)
    assert sorted(set(result.events.get_column("state").to_list())) == ["Media", "Meta", "Otras", "Popular"]
    ranking = result.node_ranking
    assert ranking is not None
    assert ranking.select("node", "users", "rank", "kept", "reason").rows() == [
        ("Popular", 3, 1, True, "top_n"),
        ("Media", 2, 2, True, "top_n"),
        ("Meta", 1, 3, True, "protected"),
        ("Rara", 1, 4, False, "outside_top_n"),
    ]


def test_dwell_fallback_only_on_last_hit_and_non_negative(tmp_path: Path) -> None:
    hits = [
        hit("a", "1", "2026-07-01 10:00:00", "A", "1", dw=99.0),
        hit("a", "1", "2026-07-01 10:00:30", "B", "2", dw=12.0),
        hit("b", "2", "2026-07-01 10:00:00", "A", "3", dw=-4.0),
    ]
    events = build_events(make_journey(tmp_path, hits), NOW).events.sort("hit_id")
    assert events.get_column("secs_to_next").to_list() == [30.0, 12.0, None]


def test_invalid_rows_and_duplicates_are_dropped_and_counted(tmp_path: Path) -> None:
    good = hit("a", "1", "2026-07-01 10:00:00", "A", "1")
    hits = [
        good,
        dict(good),
        hit(None, "1", "2026-07-01 10:00:00", "A", "2"),
        hit("a", "", "2026-07-01 10:00:00", "A", "3"),
        hit("a", "1", None, "A", "4"),
        hit("a", "1", "ayer", "A", "5"),
        hit("a", "1", "2027-01-02 00:00:00", "A", "6"),
    ]
    result = build_events(make_journey(tmp_path, hits), NOW)
    s = result.stats
    assert result.events.height == 1
    assert (s.duplicate_rows_removed, s.null_user_rows, s.null_session_rows) == (1, 1, 1)
    assert (s.null_timestamp_rows, s.unparseable_timestamp_rows, s.future_timestamp_rows) == (1, 1, 1)


def test_date_range_clip(tmp_path: Path) -> None:
    hits = [hit("a", str(d), f"2026-07-0{d} 10:00:00", "A", str(d)) for d in range(1, 6)]
    journey = make_journey(tmp_path, hits, source={"date_start": "2026-07-02", "date_end": "2026-07-04"})
    result = build_events(journey, NOW)
    assert sorted(result.events.get_column("session_id").to_list()) == ["2", "3", "4"]
    assert result.stats.out_of_range_rows == 2


def test_sampling_is_deterministic_by_user(tmp_path: Path) -> None:
    hits = [hit(f"u{i}", "1", "2026-07-01 10:00:00", "A", str(i)) for i in range(400)]
    journey = make_journey(tmp_path, hits, run={"sample_pct": 25})
    first = build_events(journey, NOW).events.get_column("user_id").to_list()
    second = build_events(journey, NOW).events.get_column("user_id").to_list()
    assert first == second
    assert 60 < len(first) < 140
    assert all(keep_user(20261210, u, 25) for u in first)


def test_segments_are_trimmed_per_hit(tmp_path: Path) -> None:
    hits = [
        hit("a", "1", "2026-07-01 10:00:00", "A", "1", ch=" Organic "),
        hit("a", "1", "2026-07-01 10:00:01", "B", "2", ch=""),
    ]
    events = build_events(make_journey(tmp_path, hits), NOW).events.sort("hit_idx")
    assert events.get_column("channel").to_list() == ["Organic", None]


def test_resolve_now_date_means_end_of_day() -> None:
    from datetime import date

    assert resolve_now(date(2026, 7, 31)) is not None
    assert str(resolve_now(date(2026, 7, 31))) == "2026-07-31 23:59:59.999999"
