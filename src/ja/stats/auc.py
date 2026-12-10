"""AUC exacto (Mann-Whitney con rango promedio para empates)."""

from __future__ import annotations

import math
from collections.abc import Sequence


def auc_from_counts(pos_counts: Sequence[float], neg_counts: Sequence[float]) -> float:
    """AUC desde conteos por valor del score, con los valores ordenados de menor a mayor.

    AUC = P(score positivo > score negativo) + ½·P(empate). Sin positivos o sin negativos devuelve nan.
    """
    if len(pos_counts) != len(neg_counts):
        raise ValueError("pos_counts y neg_counts deben tener el mismo largo")
    if any(c < 0 for c in pos_counts) or any(c < 0 for c in neg_counts):
        raise ValueError("los conteos no pueden ser negativos")
    n_pos, n_neg = math.fsum(pos_counts), math.fsum(neg_counts)
    if n_pos == 0 or n_neg == 0:
        return math.nan
    neg_below = 0.0
    wins: list[float] = []
    for pos, neg in zip(pos_counts, neg_counts, strict=True):
        wins.append(pos * (neg_below + 0.5 * neg))
        neg_below += neg
    return math.fsum(wins) / (n_pos * n_neg)


def auc_from_scores(scores: Sequence[float], labels: Sequence[bool]) -> float:
    """AUC desde scores y etiquetas (agrupa por valor de score y llama a `auc_from_counts`)."""
    if len(scores) != len(labels):
        raise ValueError("scores y labels deben tener el mismo largo")
    pos: dict[float, int] = {}
    neg: dict[float, int] = {}
    for score, label in zip(scores, labels, strict=True):
        target = pos if label else neg
        target[score] = target.get(score, 0) + 1
    keys = sorted(set(pos) | set(neg))
    return auc_from_counts([pos.get(k, 0) for k in keys], [neg.get(k, 0) for k in keys])
