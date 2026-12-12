"""Intervalos de diferencias entre dos grupos (spec 04 §3.1): proporciones (Newcombe) y medias (Welch)."""

from __future__ import annotations

import math
from collections.abc import Sequence

from scipy.stats import t as student_t  # pyright: ignore[reportMissingTypeStubs]

from ja.stats.wilson import wilson

DECIMALS = 10  # scipy: redondeo para que el golden sea igual en Windows y Linux


def newcombe_diff(x1: int, n1: int, x2: int, n2: int, z: float = 1.96) -> tuple[float, float, float]:
    """p1 − p2 con el IC híbrido de Newcombe (método 10), armado con los dos intervalos de Wilson.

    Devuelve `(diff, low, high)`; `nan` si algún grupo está vacío.
    """
    if n1 == 0 or n2 == 0:
        return (math.nan, math.nan, math.nan)
    p1, p2 = x1 / n1, x2 / n2
    l1, u1 = wilson(x1, n1, z)
    l2, u2 = wilson(x2, n2, z)
    d = p1 - p2
    return (d, d - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2), d + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2))


def welch_diff(a: Sequence[float], b: Sequence[float], level: float = 0.95) -> tuple[float, float, float]:
    """mean(a) − mean(b) con IC de Welch (varianzas distintas, grados de libertad de Welch–Satterthwaite).

    Devuelve `(diff, low, high)`; `nan` si algún grupo tiene menos de 2 valores. Si las dos varianzas son 0, el
    intervalo es el punto.
    """
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return (math.nan, math.nan, math.nan)
    m1, m2 = sum(a) / n1, sum(b) / n2
    v1 = sum((x - m1) ** 2 for x in a) / (n1 - 1)
    v2 = sum((x - m2) ** 2 for x in b) / (n2 - 1)
    d = m1 - m2
    s1, s2 = v1 / n1, v2 / n2
    se = math.sqrt(s1 + s2)
    if se == 0:
        return (d, d, d)
    df = (s1 + s2) ** 2 / (s1**2 / (n1 - 1) + s2**2 / (n2 - 1))
    half = float(student_t.ppf(0.5 + level / 2, df)) * se  # pyright: ignore[reportUnknownMemberType]
    return (round(d, DECIMALS), round(d - half, DECIMALS), round(d + half, DECIMALS))
