"""Intervalo de Wilson para una proporción."""

from __future__ import annotations

import math


def wilson(successes: float, n: float, z: float = 1.96) -> tuple[float, float]:
    """Intervalo de Wilson (95 % por defecto) para `successes` de `n`.

    Con `n = 0` no hay información: devuelve `(nan, nan)`. El intervalo se recorta a [0, 1].
    """
    if n < 0 or successes < 0 or successes > n:
        raise ValueError(f"wilson: se requiere 0 <= successes <= n (successes={successes}, n={n})")
    if n == 0:
        return (math.nan, math.nan)
    p = successes / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = z * math.sqrt(p * (1.0 - p) / n + z2 / (4.0 * n * n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))
