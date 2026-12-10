"""Valores calculados a mano (ver comentarios)."""

import math

import pytest

from ja.stats import (
    auc_from_counts,
    auc_from_scores,
    entropy_bits,
    js_divergence,
    normalized_entropy,
    paths_for_share,
    rng_for,
    robust_z,
    wilson,
)


def test_wilson_half() -> None:
    # p=0.5, n=10, z²=3.8416: centro 0.5; semiancho 1.96·sqrt(0.025+0.009604)/1.38416 = 0.263410
    low, high = wilson(5, 10)
    assert low == pytest.approx(0.236590, abs=1e-6)
    assert high == pytest.approx(0.763410, abs=1e-6)


def test_wilson_zero_successes() -> None:
    # centro = semiancho = 0.19208/1.38416 = 0.138770
    low, high = wilson(0, 10)
    assert low == 0.0
    assert high == pytest.approx(0.277540, abs=1e-6)


def test_wilson_n_zero_is_nan() -> None:
    low, high = wilson(0, 0)
    assert math.isnan(low) and math.isnan(high)


def test_wilson_rejects_invalid() -> None:
    with pytest.raises(ValueError):
        wilson(11, 10)


def test_entropy() -> None:
    assert entropy_bits([1, 1]) == pytest.approx(1.0)
    assert entropy_bits([1, 1, 1, 1]) == pytest.approx(2.0)
    assert entropy_bits([2, 1, 1]) == pytest.approx(1.5)  # p = .5, .25, .25
    assert entropy_bits([5, 0]) == 0.0
    assert entropy_bits([]) == 0.0


def test_normalized_entropy() -> None:
    assert normalized_entropy([2, 1, 1]) == pytest.approx(1.5 / math.log2(3))
    assert normalized_entropy([3, 3, 3]) == pytest.approx(1.0)
    assert normalized_entropy([7]) == 0.0


def test_paths_for_share() -> None:
    assert paths_for_share([50, 30, 15, 5], 0.8) == 2  # 80 de 100 alcanza justo
    assert paths_for_share([10, 10, 10, 10], 0.8) == 4  # 3 dan 75 %
    assert paths_for_share([5, 30, 50, 15], 0.8) == 2  # el orden de entrada no importa
    assert paths_for_share([], 0.8) == 0


def test_js_divergence() -> None:
    assert js_divergence([1, 0], [0, 1]) == pytest.approx(1.0)
    assert js_divergence([3, 1], [6, 2]) == pytest.approx(0.0)
    # m = (.75, .25); KL(p||m) = 0.207519, KL(q||m) = 0.415037
    assert js_divergence([0.5, 0.5], [1, 0]) == pytest.approx(0.311278, abs=1e-6)


def test_js_rejects_empty() -> None:
    with pytest.raises(ValueError):
        js_divergence([0, 0], [1, 1])


def test_robust_z() -> None:
    # residuos 0, 1, -1, 0, 20 → MAD = 1 → escala 1.4826
    z = robust_z([10, 11, 9, 10, 30], [10] * 5)
    assert z == pytest.approx([0, 1 / 1.4826, -1 / 1.4826, 0, 20 / 1.4826])


def test_robust_z_mad_zero() -> None:
    z = robust_z([10, 10, 10, 15, 4], [10] * 5)
    assert z == [0.0, 0.0, 0.0, math.inf, -math.inf]


def test_auc_from_counts() -> None:
    # bin1: 1·(2 + 0.5) ; bin2: 2·3 → 8.5 / 9
    assert auc_from_counts([0, 1, 2], [2, 1, 0]) == pytest.approx(8.5 / 9)
    assert auc_from_counts([1, 1], [1, 1]) == pytest.approx(0.5)
    assert math.isnan(auc_from_counts([0, 0], [1, 2]))


def test_auc_from_scores_ties() -> None:
    # positivos 0.2, 0.8; negativos 0.2, 0.5 → pares: (0.2,0.2)=½, (0.2,0.5)=0, (0.8,·)=2 → 2.5/4
    assert auc_from_scores([0.2, 0.8, 0.2, 0.5], [True, True, False, False]) == pytest.approx(0.625)


def test_rng_for_is_stable_and_name_dependent() -> None:
    a = rng_for(20261210, "markov").random(3)
    b = rng_for(20261210, "markov").random(3)
    c = rng_for(20261210, "bootstrap").random(3)
    assert list(a) == list(b)
    assert list(a) != list(c)
