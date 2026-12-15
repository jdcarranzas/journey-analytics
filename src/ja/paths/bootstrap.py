"""Intervalos por bootstrap de usuario (spec 05 §2, §3, 09 N06, D3 de la tanda 05).

Cada réplica sortea con reposición tantos usuarios como tiene el grupo y pesa cada transición por las veces que salió su
usuario: así viajan juntas todas las sesiones de una misma persona. El intervalo son los percentiles 2.5 y 97.5 de las
réplicas. El azar sale de `rng_for(seed, "paths.bootstrap/<meta>/<grupo>")`: dos corridas dan lo mismo.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from ja.paths.chain import DECIMALS, FloatArray, Flows, Solution
from ja.stats import rng_for

LEVELS = (2.5, 97.5)


@dataclass(frozen=True)
class Bootstrap:
    seed: int
    name: str  # `<meta>/<grupo>`
    reps: int

    def intervals(self, flows: Flows, statistic: Callable[[Solution], FloatArray]) -> tuple[FloatArray, FloatArray]:
        """(bajo, alto) de `statistic` (un valor por página) sobre `reps` réplicas que remuestrean usuarios."""
        rng = rng_for(self.seed, f"paths.bootstrap/{self.name}")
        n = flows.n_users
        replicas = [
            statistic(flows.solve(np.bincount(rng.integers(0, n, size=n, dtype=np.int64), minlength=n)))
            for _ in range(self.reps)
        ]
        low, high = np.percentile(np.array(replicas), LEVELS, axis=0)
        return np.round(np.asarray(low, dtype=np.float64), DECIMALS), np.round(
            np.asarray(high, dtype=np.float64), DECIMALS
        )
