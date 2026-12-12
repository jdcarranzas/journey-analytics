"""Fricción (JA-19): llegadas, sus tres resultados, referencia, `friction_tier` y `friction_pairs`."""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import polars as pl
import pytest

from ja.friction.friction import arrivals, friction_pairs, page_friction
from ja.friction.groups import ALL
from ja.harness.synthetic.specs import all_specs
from tests.friction.conftest import JOURNEYS, Run

T0 = datetime(2026, 7, 1)


def runs_from(paths: dict[str, list[tuple[str, int]]]) -> pl.DataFrame:
    """`runs` mínimos desde rutas ya colapsadas: (página, segundos desde el inicio de la sesión)."""
    rows: list[dict[str, object]] = []
    for sid, path in paths.items():
        for i, (state, secs) in enumerate(path):
            seen = [s for s, _ in path[:i]]
            rows.append(
                {"user_id": "u", "session_id": sid, "run_idx": i + 1, "state": state,
                 "run_start_ts": T0 + timedelta(seconds=secs), "prev_run_state": seen[-1] if seen else "Start",
                 "is_revisit": state in seen, "is_pingpong": i >= 2 and seen[-2] == state}
            )  # fmt: skip
    return pl.DataFrame(rows)


# Llegadas a B: s1 desde X vuelve a X en 5 s · s2 desde Y avanza a X · s3 desde X sale
# · s4 desde Z vuelve a Z (lento) · s5 desde Y va a X, ya vista (otro backtrack)
PATHS = {
    "s1": [("X", 0), ("B", 100), ("X", 105), ("C", 200)],
    "s2": [("Y", 0), ("B", 100), ("X", 200)],
    "s3": [("X", 0), ("B", 100)],
    "s4": [("Z", 0), ("B", 100), ("Z", 200), ("X", 300)],
    "s5": [("X", 0), ("Y", 100), ("B", 200), ("X", 300)],
}


def test_three_outcomes_by_hand() -> None:
    pages = {r["state"]: r for r in page_friction(arrivals(runs_from(PATHS)), structural=["C"]).to_dicts()}
    b = pages["B"]
    assert b["arrivals"] == 5
    assert b["friction_score"] == pytest.approx(3 / 5)
    assert (b["bounce_back_rate"], b["other_backtrack_rate"]) == (pytest.approx(2 / 5), pytest.approx(1 / 5))
    assert (b["exit_after_arrival_rate"], b["forward_rate"]) == (pytest.approx(1 / 5), pytest.approx(1 / 5))
    assert b["quick_bounce_rate"] == pytest.approx(1 / 5)  # solo s1 vuelve en < 10 s
    for row in pages.values():
        total = row["friction_score"] + row["exit_after_arrival_rate"] + row["forward_rate"]
        assert total == pytest.approx(1.0)
    assert "X" in pages and pages["C"]["exit_after_arrival_rate"] == 1.0


def test_reference_leaves_out_structural_pages() -> None:
    arr = arrivals(runs_from(PATHS))
    pages = page_friction(arr, structural=["C"])
    content = arr.filter(pl.col("state") != "C")
    assert pages["base_friction"].unique().to_list() == [pytest.approx(content["backtrack"].mean())]
    assert pages["base_exit_after_arrival"][0] == pytest.approx(content["exit"].mean())


def test_tier_needs_the_whole_interval_on_one_side() -> None:
    # P: 40 de 60 llegadas vuelven (above); Q: 1 de 4 (el intervalo cruza la referencia, ~0.08: typical); N: 0 (below)
    paths = {f"p{i}": [("A", 0), ("P", 10), ("A" if i < 40 else "N", 20)] for i in range(60)}
    paths |= {f"q{i}": [("A", 0), ("Q", 10), ("A" if i < 1 else "N", 20)] for i in range(4)}
    paths |= {f"n{i}": [("A", 0), ("N", 10), ("M", 20)] for i in range(200)}
    tiers = dict(page_friction(arrivals(runs_from(paths)), structural=[]).select("state", "friction_tier").rows())
    assert (tiers["P"], tiers["Q"], tiers["N"]) == ("above", "typical", "below")


def test_pairs_by_hand() -> None:
    pairs = {(r["from_state"], r["state"]): r for r in friction_pairs(arrivals(runs_from(PATHS))).to_dicts()}
    xb = pairs[("X", "B")]
    assert (xb["arrivals"], xb["bounces"], xb["bounce_back_rate"]) == (2, 1, 0.5)
    # base: llegadas a B desde Y, Z (3); de esas, van a X s2 y s5
    assert (xb["baseline_arrivals"], xb["p_back_baseline"]) == (3, pytest.approx(2 / 3))
    assert xb["bounce_lift"] == pytest.approx(0.75)
    yb = pairs[("Y", "B")]
    assert (yb["p_back_baseline"], yb["bounce_lift"]) == (0.0, None)  # nadie va a Y desde B: sin lift


def test_pair_without_real_bounce_has_lift_near_one() -> None:
    rng = np.random.default_rng(7)
    origins, nexts = ["X", "Y", "Z"], ["X", "Y", "Z", "W"]
    paths = {f"s{i}": [(str(rng.choice(origins)), 0), ("B", 10), (str(rng.choice(nexts)), 20)] for i in range(6000)}
    pairs = friction_pairs(arrivals(runs_from(paths))).filter(pl.col("state") == "B")
    assert pairs["bounce_lift"].to_list() == pytest.approx([1.0, 1.0, 1.0], abs=0.15)


@pytest.mark.parametrize("name", JOURNEYS)
def test_planted_pages_are_above(runs: dict[str, Run], name: str) -> None:
    spec = next(s for s in all_specs() if s.name == name)
    planted = [e.page for e in (spec.friction, spec.explore) if e is not None]
    assert len(planted) == 2
    steps = runs[name].friction.step_metrics.filter(pl.col("segment") == ALL)
    tiers = dict(steps.select("state", "friction_tier").rows())
    assert {tiers[p] for p in planted} == {"above"}
    total = steps["friction_score"] + steps["exit_after_arrival_rate"] + steps["forward_rate"]
    assert ((total - 1).abs() < 1e-9).all()
