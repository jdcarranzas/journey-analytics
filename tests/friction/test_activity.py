"""Actividad por página (JA-18): `step_metrics` I."""

from __future__ import annotations

import polars as pl
import pytest

from ja.friction.activity import step_activity
from ja.friction.groups import ALL
from tests.friction.conftest import JOURNEYS, Run

# s1: A → B → A → T (T = otro terminal; el 3.º paso es revisita y ping-pong) · s2: A → C · s3: B (rebote)
STEPS = [
    ("s1", 1, "A", 10.0, False, False), ("s1", 2, "B", 20.0, False, False), ("s1", 3, "A", 30.0, True, True),
    ("s1", 4, "T", None, False, False), ("s2", 1, "A", 5.0, False, False), ("s2", 2, "C", 7.0, False, False),
    ("s3", 1, "B", 40.0, False, False),
]  # fmt: skip


def _runs() -> pl.DataFrame:
    rows = [
        {"user_id": "u", "session_id": s, "run_idx": i, "state": st, "dwell_run": dw, "is_revisit": rv,
         "is_pingpong": pp, "is_exit_run": i == max(j for t, j, *_ in STEPS if t == s)}
        for s, i, st, dw, rv, pp in STEPS
    ]  # fmt: skip
    return pl.DataFrame(rows)


def test_activity_by_hand() -> None:
    out = {r["state"]: r for r in step_activity(_runs(), 3, structural=["T"], terminals=["T"]).to_dicts()}
    assert list(out) == ["A", "B", "C", "T"]
    a, b, c, t = out["A"], out["B"], out["C"], out["T"]
    assert (a["visits"], a["sessions"], a["entries"]) == (3, 2, 2)
    assert a["entry_share"] == a["session_reach"] == pytest.approx(2 / 3)
    assert a["exit_rate"] == 0.0
    assert a["to_other_terminal_rate"] == a["revisit_rate"] == a["pingpong_rate"] == pytest.approx(1 / 3)
    assert a["p50_secs"] == 10.0  # mediana de 10, 30 y 5
    assert (b["visits"], b["entries"], b["exit_rate"]) == (2, 1, 0.5)
    assert b["p50_secs"] == 20.0  # el rebote de s3 (salida) no entra, aunque traiga tiempo
    assert c["exit_rate"] == 1.0 and c["p50_secs"] is None
    assert t["is_structural"] and not a["is_structural"]
    assert (t["exit_rate"], t["p50_secs"]) == (1.0, None)


@pytest.mark.parametrize("name", JOURNEYS)
def test_journeys_step_metrics(runs: dict[str, Run], name: str) -> None:
    run = runs[name]
    steps = run.friction.step_metrics
    window = run.build.window_sessions(run.journey.config.analysis.window_days)
    everyone = steps.filter(pl.col("segment") == ALL)
    assert everyone["entries"].sum() == window.height  # cada sesión entra por una sola página
    assert everyone["state"].is_unique().all()
    for column in ("entry_share", "session_reach", "exit_rate", "to_other_terminal_rate", "revisit_rate"):
        assert steps[column].is_between(0, 1).all()
    assert (steps["sessions"] <= steps["visits"]).all()
    structural = set(run.journey.derived.structural_nodes)
    assert set(everyone.filter("is_structural")["state"]) <= structural
