"""Intervalo exacto (Garwood) para una cuenta de Poisson."""

from __future__ import annotations

from scipy.stats import chi2  # pyright: ignore[reportMissingTypeStubs]

DECIMALS = 10  # scipy: redondeo para que el golden sea igual en Windows y Linux


def poisson_ci(k: int, level: float = 0.95) -> tuple[float, float]:
    """IC exacto para la media de Poisson con `k` eventos observados: χ²(α/2; 2k)/2 a χ²(1−α/2; 2k+2)/2."""
    if k < 0:
        raise ValueError(f"poisson_ci: se requiere k >= 0 (k={k})")
    alpha = 1 - level
    lo = 0.0 if k == 0 else float(chi2.ppf(alpha / 2, 2 * k)) / 2  # pyright: ignore[reportUnknownMemberType]
    hi = float(chi2.ppf(1 - alpha / 2, 2 * k + 2)) / 2  # pyright: ignore[reportUnknownMemberType]
    return (round(lo, DECIMALS), round(hi, DECIMALS))
