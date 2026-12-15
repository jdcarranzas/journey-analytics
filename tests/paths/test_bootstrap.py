"""Intervalos por bootstrap de usuario (JA-39)."""

from __future__ import annotations

import polars as pl
import pytest

from ja.friction.groups import ALL, Coverage, Group
from ja.friction.markov import chain_steps
from ja.paths.attribution import removal_effects
from ja.paths.bootstrap import Bootstrap
from ja.paths.chain import Flows
from tests.friction.test_edges_funnels import _paths
from tests.paths.conftest import JOURNEYS, Run
from tests.paths.test_attribution import GOAL, PATHS


def _flows(users_per_session: int, repeats: int) -> Flows:
    """`PATHS` repetidas `repeats` veces; cada usuario hace `users_per_session` sesiones seguidas iguales."""
    runs = _paths(*(p for p in PATHS for _ in range(repeats)))
    index = pl.col("session_id").str.slice(1).cast(pl.Int64)
    runs = runs.with_columns(("u" + (index // users_per_session).cast(pl.String)).alias("user_id"))
    return Flows.from_steps(chain_steps(runs, GOAL), GOAL)


def _interval(flows: Flows, reps: int = 400) -> tuple[list[float], list[float]]:
    low, high = Bootstrap(7, "test", reps).intervals(flows, lambda s: removal_effects(s, 0))
    return low.tolist(), high.tolist()


def test_one_user_per_session_contains_the_point() -> None:
    flows = _flows(1, 40)
    point = removal_effects(flows.solve(), 0)
    low, high = _interval(flows)
    assert all(lo <= p <= hi for lo, p, hi in zip(low, point, high, strict=True))
    assert low[0] < high[0]  # A: hay variación


def test_repeated_sessions_of_the_same_users_widen_the_interval() -> None:
    # las mismas 200 sesiones: de a 10 por usuario o una por usuario (equivale a remuestrear sesiones)
    clustered, independent = _flows(10, 40), _flows(1, 40)
    assert clustered.n_users == 20 and independent.n_users == 200
    (lo_c, hi_c), (lo_i, hi_i) = _interval(clustered), _interval(independent)
    assert all(hc - lc > hi - li for lc, hc, li, hi in zip(lo_c, hi_c, lo_i, hi_i, strict=True) if hi > li)


def test_same_seed_and_name_give_the_same_interval() -> None:
    flows = _flows(1, 10)
    assert _interval(flows, 50) == _interval(flows, 50)
    other = Bootstrap(7, "other", 50).intervals(flows, lambda s: removal_effects(s, 0))
    assert other[0].tolist() != _interval(flows, 50)[0]


def test_bootstrap_minimum_applies_to_all_too() -> None:
    groups = [Group(ALL, ALL, pl.DataFrame({"x": range(10)})), Group("s", "v", pl.DataFrame({"x": range(30)}))]
    coverage = Coverage("t", 5, "paths")
    assert [g.value for g in coverage.included("b", groups, ("min_bootstrap_sessions", 20))] == ["v"]
    assert coverage.frame()["reason"].to_list() == ["10 sessions < min_bootstrap_sessions 20", ""]


@pytest.mark.parametrize("name", JOURNEYS)
def test_journeys_intervals_only_in_large_groups(runs: dict[str, Run], name: str) -> None:
    paths, minimum = runs[name].paths, runs[name].journey.config.thresholds.min_bootstrap_sessions
    coverage = paths.segment_coverage.filter(pl.col("analysis").str.contains("bootstrap"))
    big = coverage.filter(pl.col("status") == "included")
    assert (big["sessions"] >= minimum).all() and (
        coverage.filter(pl.col("status") == "skipped")["sessions"] < minimum
    ).all()
    value = paths.page_value
    assert value is not None
    with_interval = value.filter(pl.col("dl_low").is_not_null()).select("segment", "segment_value").unique()
    expected = big.filter(pl.col("analysis") == "page_value_bootstrap").select("segment", "segment_value")
    assert sorted(with_interval.rows()) == sorted(expected.rows())
    inside = value.drop_nulls("dl_low")
    assert (inside["dl_low"] <= inside["dl_high"]).all()
    assert (value.filter(pl.col("dl_low").is_null())["dl_high"].is_null()).all()
