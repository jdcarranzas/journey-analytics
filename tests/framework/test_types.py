"""Tipo de journey de la sesión (JA-49): una visita por regla, y la primera regla gana."""

from __future__ import annotations

import polars as pl
import pytest

from ja.framework.stages import stage_columns
from ja.framework.types import TYPES
from tests.framework.test_stages import FW, _runs  # pyright: ignore[reportPrivateUsage]

CASES = {
    "high_value": [("A", 40), ("N", None)],
    "friction": [("B", 5), ("A", 5), ("B", 5), ("A", 5)],  # 2 bajadas sin avanzar
    "unresolved": [("A", 10), ("X", 50)],
    "exploratory_gain": [("A", 40), ("B", 40)],
    "exploratory_pages": [("L", 40), ("A", 40)],
    "quick": [("B", 90)],
    "both": [("C", 5), ("A", 5), ("C", 5), ("A", 5), ("N", None)],  # fricción y acción siguiente: gana High-value
    "outside": [("X", 90)],
}


def _types(fw: object = FW) -> dict[str, str | None]:
    frame = stage_columns(_runs(**CASES), fw)  # type: ignore[arg-type]
    types = dict(zip(frame["session_id"], frame["journey_type"], strict=True))
    return {sid: types.get(sid) for sid in CASES}


def test_one_visit_per_rule_and_the_first_rule_wins() -> None:
    assert _types() == {
        "high_value": "High-value", "friction": "Friction", "unresolved": "Unresolved",
        "exploratory_gain": "Exploratory", "exploratory_pages": "Exploratory", "quick": "Quick answer",
        "both": "High-value", "outside": None,
    }  # fmt: skip


def test_without_quick_answer_a_single_read_is_unresolved() -> None:
    assert _types(FW.model_copy(update={"quick_answer": False}))["quick"] == "Unresolved"


@pytest.mark.parametrize("min_pages", [2, 3])
def test_every_framework_visit_has_exactly_one_type(min_pages: int) -> None:
    fw = FW.model_copy(update={"explore_min_pages": min_pages})
    frame = stage_columns(_runs(**CASES), fw)
    assert frame["journey_type"].is_in(list(TYPES)).all() and frame.filter(pl.col("journey_type").is_null()).is_empty()
