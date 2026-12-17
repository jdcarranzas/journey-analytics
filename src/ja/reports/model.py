"""Modelo `ja-report/1` (spec 07 §4.2): el JSON del que sale cada página. Claves desconocidas = error.

Cada número lleva su procedencia: una `Ref` (`key` del catálogo + filtro + valor). `trace` vuelve a sacar cada `Ref`
de las tablas de la corrida y exige que cada número de un KPI o de los datos de un elemento sea el de una de sus `Ref`.
Reglas de la página resumida que se validan sin datos (spec 07 §4.1): máx. 4 KPIs, 4 oraciones y 3 tarjetas, y la
pregunta fija de la etapa.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterator, Mapping
from typing import Any, Literal

import polars as pl
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from ja.reports.catalog import CatalogError, Scalar, check_where, metric, resolve

SCHEMA = "ja-report/1"
Stage = Literal["explore", "friction", "paths", "framework"]
QUESTIONS: dict[str, str] = {
    "explore": "Can we trust the data, and who visits?",
    "friction": "How far do people get, and where do they get stuck?",
    "paths": "Which routes and pages go hand in hand with success?",
    "framework": "Do people move from uncertainty to an informed decision?",
}
MAX_SUMMARY_CARDS = 3


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _in_catalog(key: str) -> str:
    try:
        metric(key)
    except CatalogError as exc:
        raise ValueError(str(exc)) from None
    return key


class Ref(_Strict):
    key: str
    where: dict[str, Scalar | list[Scalar]] = {}
    value: Any

    @model_validator(mode="after")
    def _known(self) -> Ref:
        try:
            check_where(self.key, self.where)
        except CatalogError as exc:
            raise ValueError(str(exc)) from None
        return self


class Kpi(_Strict):
    key: str
    label: str
    value: Scalar
    display: str
    sub: str
    refs: list[Ref] = Field(min_length=1)  # la primera es el valor; las demás, la comparación

    _key = field_validator("key")(_in_catalog)

    @model_validator(mode="after")
    def _first_ref_is_the_value(self) -> Kpi:
        if self.refs[0].key != self.key or self.refs[0].value != self.value:
            raise ValueError("refs[0] debe ser la referencia del valor del KPI (misma key y valor)")
        return self


class Sentence(_Strict):
    text: str
    metric: str
    refs: list[Ref] = Field(min_length=1)

    _metric = field_validator("metric")(_in_catalog)


class Element(_Strict):
    type: Literal["chart", "bars", "pairs", "health", "table", "note", "text"]
    data: dict[str, Any]
    refs: list[Ref] = []


class Card(_Strict):
    key: str
    title: str
    subtitle: str = ""
    elements: list[Element] = Field(min_length=1)

    _key = field_validator("key")(_in_catalog)


class Block(_Strict):
    layout: Literal["pair", "full"]
    cards: list[Card] = Field(min_length=1)


class Header(_Strict):
    journey_id: str
    stage: Stage
    page: Literal["summary", "full"] = "summary"
    question: str
    context: list[str]
    updated: str  # `data_end` de la corrida, YYYY-MM-DD (D4)

    @model_validator(mode="after")
    def _fixed_question(self) -> Header:
        if self.question != QUESTIONS[self.stage]:
            raise ValueError(f"la pregunta de {self.stage} es fija: {QUESTIONS[self.stage]!r}")
        return self


class Report(_Strict):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    schema_: Literal["ja-report/1"] = Field(alias="schema")
    header: Header
    kpis: list[Kpi] = Field(max_length=4)
    see: list[Sentence] = Field(max_length=4)
    blocks: list[Block]
    foot: str

    @model_validator(mode="after")
    def _summary_shows_three_things_first(self) -> Report:
        cards = sum(len(b.cards) for b in self.blocks)
        if self.header.page == "summary" and cards > MAX_SUMMARY_CARDS:
            raise ValueError(f"una página resumida tiene máx. {MAX_SUMMARY_CARDS} tarjetas; tiene {cards}")
        return self

    def to_json(self) -> str:
        """JSON canónico (claves en orden de modelo, sin espacios de más): el que va al golden y al HTML."""
        return json.dumps(self.model_dump(mode="json", by_alias=True), ensure_ascii=False, separators=(",", ":"))


class ReportError(ValueError):
    """Error de un JSON de reporte: dice qué campo y por qué."""


def load_report(data: str | Mapping[str, Any]) -> Report:
    raw = json.loads(data) if isinstance(data, str) else data
    try:
        return Report.model_validate(raw)
    except ValidationError as exc:
        problems = [f"  - {'.'.join(str(p) for p in e['loc']) or '(raíz)'}: {_reason(e)}" for e in exc.errors()]
        raise ReportError("Reporte inválido:\n" + "\n".join(problems)) from exc


def _reason(err: Any) -> str:
    if err["type"] == "extra_forbidden":
        return "clave desconocida (¿typo?)"
    if err["type"] == "missing":
        return "campo obligatorio"
    return str(err["msg"]).removeprefix("Value error, ")


def _refs(report: Report) -> Iterator[tuple[str, list[Ref], Any]]:
    """(dónde, refs, números que deben salir de esas refs) por cada pieza de la página."""
    for i, k in enumerate(report.kpis):
        yield f"kpis.{i}", k.refs, k.value
    for i, s in enumerate(report.see):
        yield f"see.{i}", s.refs, None
    for b, block in enumerate(report.blocks):
        for c, card in enumerate(block.cards):
            for e, element in enumerate(card.elements):
                yield f"blocks.{b}.cards.{c}.elements.{e}", element.refs, element.data


def _numbers(value: Any) -> Iterator[float]:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return
    if isinstance(value, int | float):
        yield float(value)
    elif isinstance(value, Mapping):
        for v in value.values():  # pyright: ignore[reportUnknownVariableType]
            yield from _numbers(v)
    elif isinstance(value, list):
        for v in value:  # pyright: ignore[reportUnknownVariableType]
            yield from _numbers(v)


def _same(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=0, abs_tol=1e-9)


def trace(report: Report, tables: Mapping[str, pl.DataFrame]) -> list[str]:
    """Problemas de procedencia: refs que no dan su valor y números sin una ref que los respalde. Vacío = todo ok."""
    problems: list[str] = []
    for where, refs, shown in _refs(report):
        backed: list[float] = []
        for j, ref in enumerate(refs):
            got = resolve(ref.key, ref.where, tables)
            if json.dumps(got, default=str) != json.dumps(ref.value, default=str) and not (
                isinstance(got, int | float) and isinstance(ref.value, int | float) and _same(got, ref.value)
            ):
                problems.append(f"{where}.refs.{j} ({ref.key}): la tabla da {got!r}, el JSON dice {ref.value!r}")
            backed += _numbers(ref.value)
        for n in _numbers(shown):
            if not any(_same(n, b) for b in backed):
                problems.append(f"{where}: el número {n} no sale de ninguna de sus refs")
    return problems
