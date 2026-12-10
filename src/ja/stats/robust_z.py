"""z robusto con MAD escalado."""

from __future__ import annotations

import math
from collections.abc import Sequence
from statistics import median

MAD_SCALE = 1.4826


def robust_z(values: Sequence[float], expected: Sequence[float]) -> list[float]:
    """z robusto = (observado − esperado) / (1.4826 · MAD de los residuos).

    Si el MAD es 0 (casi todos los residuos iguales) no se divide por cero: un residuo nulo da z = 0 y uno
    no nulo da ±inf (cualquier desvío es inusual cuando el resto coincide exactamente con lo esperado).
    """
    if len(values) != len(expected):
        raise ValueError("values y expected deben tener el mismo largo")
    if not values:
        return []
    residuals = [v - e for v, e in zip(values, expected, strict=True)]
    center = median(residuals)
    scale = MAD_SCALE * median(abs(r - center) for r in residuals)
    if scale > 0:
        return [r / scale for r in residuals]
    return [0.0 if r == 0 else math.copysign(math.inf, r) for r in residuals]
