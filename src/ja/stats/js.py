"""Divergencia de Jensen-Shannon (base 2)."""

from __future__ import annotations

import math
from collections.abc import Sequence


def _normalize(values: Sequence[float], name: str) -> list[float]:
    if any(v < 0 for v in values):
        raise ValueError(f"{name}: valores negativos")
    total = math.fsum(values)
    if total <= 0:
        raise ValueError(f"{name}: la suma debe ser positiva")
    return [v / total for v in values]


def js_divergence(p: Sequence[float], q: Sequence[float]) -> float:
    """Divergencia de Jensen-Shannon en base 2, en [0, 1]. `p` y `q` se normalizan (pueden ser conteos)."""
    if len(p) != len(q):
        raise ValueError("p y q deben tener el mismo largo")
    pn, qn = _normalize(p, "p"), _normalize(q, "q")
    terms: list[float] = []
    for a, b in zip(pn, qn, strict=True):
        m = (a + b) / 2
        if a > 0:
            terms.append(0.5 * a * math.log2(a / m))
        if b > 0:
            terms.append(0.5 * b * math.log2(b / m))
    return min(1.0, max(0.0, math.fsum(terms)))
