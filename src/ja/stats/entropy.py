"""Entropía de Shannon (bits) y concentración de conteos."""

from __future__ import annotations

import math
from collections.abc import Sequence


def _positive(counts: Sequence[float]) -> list[float]:
    if any(c < 0 for c in counts):
        raise ValueError("los conteos no pueden ser negativos")
    return [float(c) for c in counts if c > 0]


def entropy_bits(counts: Sequence[float]) -> float:
    """Entropía en bits de la distribución dada por `counts`. Sin conteos positivos devuelve 0."""
    values = _positive(counts)
    total = math.fsum(values)
    if total == 0:
        return 0.0
    return max(0.0, -math.fsum((c / total) * math.log2(c / total) for c in values))


def normalized_entropy(counts: Sequence[float]) -> float:
    """Entropía dividida por log2(k), con k = categorías con conteo positivo.

    Con k <= 1 no hay diversidad posible y se devuelve 0.
    """
    k = len(_positive(counts))
    if k <= 1:
        return 0.0
    return min(1.0, entropy_bits(counts) / math.log2(k))


def paths_for_share(counts: Sequence[float], share: float = 0.8) -> int:
    """Mínimo número de categorías (de mayor a menor) que acumulan al menos `share` del total."""
    if not 0 < share <= 1:
        raise ValueError("share debe estar en (0, 1]")
    values = sorted(_positive(counts), reverse=True)
    total = math.fsum(values)
    if total == 0:
        return 0
    target = share * total * (1 - 1e-12)
    acc = 0.0
    for i, value in enumerate(values, start=1):
        acc += value
        if acc >= target:
            return i
    return len(values)
