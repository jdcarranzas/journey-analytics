"""Marco de etapas para journeys educativos (spec 06).

Corre después de Paths y antes de los reportes, solo en journeys con bloque `framework`. Agrega a `sessions` las
columnas de etapa de cada visita (`ja.framework.stages`).
"""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from ja.builder import BuildResult
from ja.config import Journey
from ja.framework.stages import add_stage_columns

__all__ = ["FrameworkResult", "run_framework"]


@dataclass
class FrameworkResult:
    sessions: pl.DataFrame  # `sessions` con las columnas del marco


def run_framework(result: BuildResult, journey: Journey) -> FrameworkResult | None:
    """None si el journey no tiene marco: no escribe nada y sus tablas no cambian."""
    fw = journey.config.framework
    if fw is None:
        return None
    return FrameworkResult(sessions=add_stage_columns(result.sessions, result.runs, fw))
