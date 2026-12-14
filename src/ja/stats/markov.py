"""Absorción de una cadena de Markov desde conteos de transiciones."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray


def absorption(
    moves: NDArray[np.int64], absorbed: NDArray[np.int64], step_weight: NDArray[np.float64]
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """(probabilidad de cada absorbente, pasos esperados) desde cada estado transitorio.

    `moves[i, j]` = transiciones i → j entre transitorios; `absorbed[i, t]` = de i al absorbente t; `step_weight[i]` =
    cuántos pasos cuenta una visita a i (1, o 0 para `Start`). Con Q y R por máxima verosimilitud resuelve
    (I − Q)·X = [R | step_weight]: es N·R y N·step_weight, con N = (I − Q)⁻¹ la matriz fundamental.

    La eliminación es elemento a elemento, sin BLAS, para que Windows y Linux den el mismo resultado. No hace falta
    pivotear: I − Q es diagonalmente dominante.
    """
    total = moves.sum(axis=1) + absorbed.sum(axis=1)
    if (total == 0).any():
        raise ValueError("hay estados transitorios sin transiciones de salida")
    n = len(total)
    a = np.eye(n) - moves / total[:, None]
    b = np.column_stack([absorbed / total[:, None], step_weight]).astype(np.float64)
    for i in range(n):
        if a[i, i] < 1e-12:
            raise ValueError("hay estados que nunca llegan a un absorbente")
        b[i] /= a[i, i]
        a[i] /= a[i, i]
        factor = a[:, i].copy()
        factor[i] = 0.0
        a -= factor[:, None] * a[i]
        b -= factor[:, None] * b[i]
    return b[:, :-1], b[:, -1]
