"""Propiedades con hypothesis."""

import math

from hypothesis import given
from hypothesis import strategies as st

from ja.stats import auc_from_counts, auc_from_scores, entropy_bits, js_divergence, normalized_entropy, wilson

counts = st.lists(st.integers(min_value=0, max_value=1000), min_size=1, max_size=20)


@given(st.integers(0, 500), st.integers(0, 500))
def test_wilson_contains_point_estimate(a: int, b: int) -> None:
    n = a + b
    low, high = wilson(a, n)
    if n == 0:
        assert math.isnan(low)
        return
    assert 0.0 <= low <= a / n + 1e-12
    assert a / n - 1e-12 <= high <= 1.0


@given(counts)
def test_entropy_ranges(c: list[int]) -> None:
    k = sum(1 for x in c if x > 0)
    h = entropy_bits(c)
    assert 0.0 <= h <= math.log2(max(k, 1)) + 1e-9
    assert 0.0 <= normalized_entropy(c) <= 1.0


@given(counts.filter(lambda c: sum(c) > 0), st.data())
def test_js_symmetric_and_bounded(p: list[int], data: st.DataObject) -> None:
    q = data.draw(
        st.lists(st.integers(0, 1000), min_size=len(p), max_size=len(p)).filter(lambda q: sum(q) > 0)
    )
    d = js_divergence(p, q)
    assert 0.0 <= d <= 1.0
    assert math.isclose(d, js_divergence(q, p), abs_tol=1e-12)
    assert js_divergence(p, p) <= 1e-12


@given(counts, counts, st.integers(1, 50))
def test_auc_invariant_to_count_scaling(pos: list[int], neg: list[int], k: int) -> None:
    n = min(len(pos), len(neg))
    pos, neg = pos[:n], neg[:n]
    a = auc_from_counts(pos, neg)
    b = auc_from_counts([x * k for x in pos], [x * k for x in neg])
    if math.isnan(a):
        assert math.isnan(b)
    else:
        assert math.isclose(a, b, abs_tol=1e-12)
        assert 0.0 <= a <= 1.0


@given(
    st.lists(st.tuples(st.integers(0, 20), st.booleans()), min_size=2, max_size=60),
    st.floats(0.1, 100),
    st.floats(-100, 100),
)
def test_auc_invariant_to_score_rescaling(rows: list[tuple[int, bool]], scale: float, shift: float) -> None:
    scores = [float(s) for s, _ in rows]
    labels = [label for _, label in rows]
    a = auc_from_scores(scores, labels)
    b = auc_from_scores([s * scale + shift for s in scores], labels)
    if math.isnan(a):
        assert math.isnan(b)
    else:
        assert math.isclose(a, b, abs_tol=1e-12)
