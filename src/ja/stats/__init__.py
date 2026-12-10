"""Funciones estadísticas puras usadas por todo el motor."""

from ja.stats.auc import auc_from_counts, auc_from_scores
from ja.stats.entropy import entropy_bits, normalized_entropy, paths_for_share
from ja.stats.js import js_divergence
from ja.stats.rng import rng_for
from ja.stats.robust_z import MAD_SCALE, robust_z
from ja.stats.wilson import wilson

__all__ = [
    "MAD_SCALE",
    "auc_from_counts",
    "auc_from_scores",
    "entropy_bits",
    "js_divergence",
    "normalized_entropy",
    "paths_for_share",
    "rng_for",
    "robust_z",
    "wilson",
]
