"""Diferencias entre dos grupos (JA-20): Newcombe y Welch contra valores calculados a mano."""

from __future__ import annotations

import math

import pytest

from ja.stats import newcombe_diff, welch_diff


def test_newcombe_published_example() -> None:
    # Newcombe (1998), método 10: 56/70 contra 48/80 → 0.2000 (0.0524, 0.3339)
    d, lo, hi = newcombe_diff(56, 70, 48, 80)
    assert (d, lo, hi) == (pytest.approx(0.2), pytest.approx(0.0524, abs=5e-5), pytest.approx(0.3339, abs=5e-5))


def test_newcombe_is_antisymmetric_and_handles_empty_groups() -> None:
    d, lo, hi = newcombe_diff(9, 10, 3, 10)
    d2, lo2, hi2 = newcombe_diff(3, 10, 9, 10)
    assert (d2, lo2, hi2) == (pytest.approx(-d), pytest.approx(-hi), pytest.approx(-lo))
    assert all(math.isnan(x) for x in newcombe_diff(1, 0, 1, 5))


def test_welch_by_hand() -> None:
    # a: media 3, var 2.5 (n=5) · b: media 7, var 14 (n=6) → se² = 0.5 + 2.333 = 2.8333
    # gl = 2.8333² / (0.5²/4 + 2.3333²/5) = 6.972 · t(0.975, 6.972) = 2.3667 → ±3.984
    d, lo, hi = welch_diff([1, 2, 3, 4, 5], [2, 4, 6, 8, 10, 12])
    assert d == -4.0
    assert (lo, hi) == (pytest.approx(-7.9835, abs=1e-3), pytest.approx(-0.0165, abs=1e-3))


def test_welch_edge_cases() -> None:
    assert all(math.isnan(x) for x in welch_diff([1.0], [1.0, 2.0]))
    assert welch_diff([2.0, 2.0], [1.0, 1.0, 1.0]) == (1.0, 1.0, 1.0)
