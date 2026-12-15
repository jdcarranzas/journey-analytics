"""Grupos (`ALL` + un grupo por valor de cada segmento) y `segment_coverage` (spec 04, 05, 07 §1.1, 01 §5.6).

Todas las tablas agregadas de Friction se calculan por grupo y llevan `segment`, `segment_value` (`ALL`/`ALL` o el
segmento y su valor). Los segmentos son `segments_all` (los de la config + `visit_type`), con el valor de la sesión
del Builder (`unknown` y `Other` incluidos). Valores en orden alfabético.

Un grupo con menos de `thresholds.min_segment_sessions` sesiones no corre ningún análisis de Friction y queda `skipped`
en `segment_coverage`; `ALL` siempre corre.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

import polars as pl

from ja.config import Journey

ALL = "ALL"
SESSION_KEY = ["user_id", "session_id"]
COVERAGE_COLUMNS = ["journey_id", "stage", "analysis", "segment", "segment_value", "sessions", "status", "reason"]


@dataclass(frozen=True)
class Group:
    segment: str
    value: str
    sessions: pl.DataFrame  # filas de `sessions` del grupo

    @property
    def keys(self) -> pl.DataFrame:
        return self.sessions.select(SESSION_KEY)

    def tag(self, frame: pl.DataFrame, journey_id: str) -> pl.DataFrame:
        """Antepone `journey_id`, `segment`, `segment_value`."""
        lead = ["journey_id", "segment", "segment_value"]
        tagged = frame.with_columns(
            pl.lit(journey_id).alias("journey_id"),
            pl.lit(self.segment).alias("segment"),
            pl.lit(self.value).alias("segment_value"),
        )
        return tagged.select([*lead, *[c for c in frame.columns if c not in lead]])


def session_groups(sessions: pl.DataFrame, segments: tuple[str, ...]) -> list[Group]:
    """`ALL` y luego, por segmento (en el orden de la config) y valor (alfabético), sus sesiones."""
    groups = [Group(ALL, ALL, sessions)]
    for segment in segments:
        label = pl.col(segment).cast(pl.String)  # los flags y `achieved_primary_goal` son 0/1
        for value in sorted(sessions.select(label).to_series().unique().drop_nulls().to_list()):
            groups.append(Group(segment, value, sessions.filter(label == value)))
    return groups


@dataclass
class Coverage:
    """Acumula las filas de `segment_coverage` mientras cada análisis recorre los grupos."""

    journey_id: str
    min_sessions: int
    stage: str = "friction"
    rows: list[dict[str, object]] = field(default_factory=list[dict[str, object]])

    def included(self, analysis: str, groups: list[Group], minimum: tuple[str, int] | None = None) -> Iterator[Group]:
        """Los grupos que corren `analysis`; registra cada grupo como `included` o `skipped`.

        Sin `minimum`, `ALL` corre siempre y los demás grupos piden `min_segment_sessions`. Con `minimum` (nombre del
        umbral y valor), todos los grupos lo piden, también `ALL`.
        """
        name, floor = minimum or ("min_segment_sessions", self.min_sessions)
        for g in groups:
            n = g.sessions.height
            ok = (g.segment == ALL and minimum is None) or n >= floor
            reason = "" if ok else f"{n} sessions < {name} {floor}"
            self.rows.append(
                {"journey_id": self.journey_id, "stage": self.stage, "analysis": analysis, "segment": g.segment,
                 "segment_value": g.value, "sessions": n, "status": "included" if ok else "skipped", "reason": reason}
            )  # fmt: skip
            if ok:
                yield g

    def frame(self) -> pl.DataFrame:
        schema = dict.fromkeys(COVERAGE_COLUMNS, pl.String) | {"sessions": pl.Int64}
        return pl.DataFrame(self.rows, schema=schema, orient="row").select(COVERAGE_COLUMNS)


def per_group(
    analysis: str,
    groups: list[Group],
    coverage: Coverage,
    compute: Callable[[Group], pl.DataFrame],
) -> pl.DataFrame:
    """Corre `compute` en cada grupo incluido y concatena con `journey_id`, `segment`, `segment_value`."""
    frames = [g.tag(compute(g), coverage.journey_id) for g in coverage.included(analysis, groups)]
    return pl.concat(frames, how="vertical") if frames else pl.DataFrame()


def journey_groups(sessions: pl.DataFrame, journey: Journey) -> tuple[list[Group], Coverage]:
    config = journey.config
    groups = session_groups(sessions, journey.derived.segments_all)
    return groups, Coverage(config.journey_id, config.thresholds.min_segment_sessions)
