"""Piezas comunes de las páginas: referencias sacadas de las tablas, encabezado y pie."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta

import polars as pl

from ja.config import Journey
from ja.reports.catalog import Scalar, resolve
from ja.reports.fmt import fmt
from ja.reports.model import QUESTIONS, Header, Ref, Stage

FOOT = "Built only from this run's tables. Descriptive only: what goes hand in hand, not why."


def previous_week(tables: Mapping[str, pl.DataFrame], updated: str) -> str | None:
    """`as_of_date` (ISO) de la foto más reciente de una semana lunes–domingo anterior a `updated` (D8), o None."""
    snap = tables.get("history/eda_data_card")
    if snap is None or not updated:
        return None
    day = date.fromisoformat(updated)
    monday = day - timedelta(days=day.weekday())
    earlier = [d for d in snap["as_of_date"].unique().to_list() if d < monday]
    return max(earlier).isoformat() if earlier else None


class Source:
    """Las tablas de la corrida; cada número de una página sale de aquí con su `Ref`."""

    def __init__(self, tables: Mapping[str, pl.DataFrame], journey: Journey, updated: str) -> None:
        self.tables = tables
        self.journey = journey
        self.updated = updated
        self.previous = previous_week(tables, updated)

    def ref(self, key: str, **where: Scalar | list[Scalar]) -> Ref:
        return Ref(key=key, where=where, value=resolve(key, where, self.tables))

    def has(self, table: str) -> bool:
        return table in self.tables and self.tables[table].height > 0

    def header(self, stage: Stage, context: list[str]) -> Header:
        return Header(
            journey_id=self.journey.config.journey_id,
            stage=stage,
            question=QUESTIONS[stage],
            context=context,
            updated=self.updated,
        )

    def context(self) -> list[str]:
        """Encabezado común: ventana, sesiones y usuarios, dónde empiezan las sesiones y qué significa éxito."""
        start, end = self.ref("explore.window_start"), self.ref("explore.window_end")
        days, sessions, users = self.ref("explore.window_days"), self.ref("explore.sessions"), self.ref("explore.users")
        return [
            f"Window: {fmt(days.value, 'int')} days, {start.value} to {end.value}",
            f"{fmt(sessions.value, 'int')} sessions from {fmt(users.value, 'int')} users",
            self.starts(),
            self.success(),
        ]

    def success(self) -> str:
        """Qué significa éxito en este journey, para el encabezado."""
        goal = self.journey.config.primary_goal()
        if goal is None:
            return "Success: no goal page; read as how deep people go"
        return f"Success: {goal.label} (reaching {', '.join(goal.nodes)})"

    def starts(self) -> str:
        start = self.journey.config.sessions.start_at
        return f"Sessions start at {', '.join(start)}" if start else "Sessions start at any page"
