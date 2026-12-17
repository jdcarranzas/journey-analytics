"""Página resumida de Friction (JA-44, spec 07 §4.1): "How far do people get, and where do they get stuck?".

1. El resultado por grupo (`outcome_summary`): con meta, la tasa de meta primaria; sin meta, la de sesiones de más de
   una página. Cada tasa con su Wilson; la comparación es el rango entre segmentos (D6).
2. Dónde se atasca la gente: páginas con `friction_reading` `friction`, `friction_small` o `navigation` (`step_metrics`,
   `ALL`), con su etiqueta en texto y color (D10) y su `friction_score` con IC.
3. Qué pasa desde cada página: con meta, la probabilidad de llegar a la meta desde las páginas más visitadas
   (`p_goal`) y cuántos terminan cada embudo (`funnel_summary`); sin meta, a dónde van después del inicio (`edges`).
"""

from __future__ import annotations

import polars as pl

from ja.friction.groups import ALL
from ja.reports.fmt import fmt
from ja.reports.labels import group_label
from ja.reports.model import Block, Card, Element, Kpi, Ref, Report, Sentence
from ja.reports.page import FOOT, Source

READINGS = {  # lectura → (etiqueta, tono); el orden es el de la lista
    "friction": ("Possible friction", "bad"),
    "friction_small": ("Small cost", "warn"),
    "navigation": ("Exploring", "mute"),
}
MAX_STUCK = 6
MAX_PAGES = 6
EVERYONE = {"segment": ALL, "segment_value": ALL}


def friction_page(src: Source) -> Report:
    outcome = Outcome(src)
    return Report.model_validate(
        {
            "schema": "ja-report/1",
            "header": src.header("friction", src.context()),
            "kpis": [outcome.kpi(), _stuck_kpi(src)],
            "see": (_cost_sentences(src) + outcome.see())[:4],
            "blocks": [
                Block(layout="full", cards=[outcome.card()]),
                Block(layout="pair", cards=[_stuck(src), _next(src)]),
            ],
            "foot": FOOT,
        }
    )


class Outcome:
    """El resultado: tasa de meta o de sesiones de más de una página, en `ALL` y por grupo."""

    def __init__(self, src: Source) -> None:
        self.src = src
        self.goal = src.journey.config.primary_goal()
        self.prefix = "friction.goal" if self.goal else "friction.multipage"
        self.label = f"Reach {self.goal.label}" if self.goal else "Go past the first page"
        self.groups = src.tables["outcome_summary"].select("segment", "segment_value").rows()

    def refs(self, segment: str, value: str) -> tuple[Ref, Ref, Ref]:
        where = {"segment": segment, "segment_value": value}
        return tuple(self.src.ref(f"{self.prefix}_{k}", **where) for k in ("rate", "ci_low", "ci_high"))  # type: ignore[return-value]

    def extremes(self) -> tuple[tuple[str, str, Ref], tuple[str, str, Ref]] | None:
        rated = [(s, v, self.refs(s, v)[0]) for s, v in self.groups if s != ALL]
        rated = [r for r in rated if r[2].value is not None]
        if not rated:
            return None
        ordered = sorted(rated, key=lambda r: (r[2].value, r[0], r[1]))
        return ordered[0], ordered[-1]

    def kpi(self) -> Kpi:
        rate, low, high = self.refs(ALL, ALL)
        refs, sub = [rate, low, high], fmt((low.value, high.value), "ci")
        ends = self.extremes()
        if ends:
            (s0, v0, r0), (s1, v1, r1) = ends
            low_end = f"{fmt(r0.value, 'pct')} ({group_label(s0, v0)})"
            high_end = f"{fmt(r1.value, 'pct')} ({group_label(s1, v1)})"
            sub += f"; by segment from {low_end} to {high_end}"
            refs += [r0, r1]
        return Kpi(key=f"{self.prefix}_rate", label=self.label, value=rate.value, display=fmt(rate.value, "pct"),
                   sub=sub, refs=refs)  # fmt: skip

    def see(self) -> list[Sentence]:
        """Grupos cuyo intervalo entero queda sobre o bajo el intervalo de `ALL` (D7: con intervalo y comparación)."""
        _, low, high = self.refs(ALL, ALL)
        out: list[Sentence] = []
        for segment, value in self.groups:
            if segment == ALL:
                continue
            rate, g_low, g_high = self.refs(segment, value)
            if g_low.value is None or g_high.value is None or low.value is None or high.value is None:
                continue
            side = "above" if g_low.value > high.value else "below" if g_high.value < low.value else None
            if side:
                text = (f"{group_label(segment, value)}: {self.label.lower()} {fmt(rate.value, 'pct')} "
                        f"({fmt((g_low.value, g_high.value), 'ci')}), {side} the whole journey "
                        f"({fmt((low.value, high.value), 'ci')}).")  # fmt: skip
                out.append(Sentence(text=text, metric=f"{self.prefix}_rate", refs=[rate, g_low, g_high, low, high]))
        return out[:4]

    def card(self) -> Card:
        rows: list[dict[str, object]] = []
        refs: list[Ref] = []
        for segment, value in self.groups:
            rate, low, high = self.refs(segment, value)
            refs += [rate, low, high]
            label = "All sessions" if segment == ALL else group_label(segment, value)
            display = f"{fmt(rate.value, 'pct')} · {fmt((low.value, high.value), 'ci')}"
            rows.append({"label": label, "value": rate.value, "display": display})
        what = f"Share of sessions that reach {self.goal.label}" if self.goal else "Share of sessions with 2+ pages"
        return Card(key=f"{self.prefix}_rate", title="The outcome", subtitle=f"{what}, by segment",
                    elements=[Element(type="bars", data={"rows": rows}, refs=refs)])  # fmt: skip


def _readings(src: Source) -> pl.DataFrame:
    steps = src.tables["step_metrics"].filter(
        (pl.col("segment") == ALL) & pl.col("friction_reading").is_in(list(READINGS))
    )
    order = pl.col("friction_reading").replace_strict({k: i for i, k in enumerate(READINGS)}, return_dtype=pl.Int64)
    return steps.sort([order, pl.col("friction_score"), pl.col("state")], descending=[False, True, False])


def _cost_sentences(src: Source) -> list[Sentence]:
    """Páginas con costo (`friction`, `friction_small`): cuánto se vuelve contra lo usual y qué costo va con eso."""
    out: list[Sentence] = []
    costly = _readings(src).filter(pl.col("friction_reading") != "navigation")
    for state in costly["state"].head(2):
        where = {**EVERYONE, "state": state}
        score, low, high, base = (src.ref(f"friction.{k}", **where) for k in ("score", "ci_low", "ci_high", "base"))
        cost_refs, cost = _cost(src, where)
        text = (
            f"{state}: {fmt(score.value, 'pct')} of arrivals go back ({fmt((low.value, high.value), 'ci')}), above the "
            f"usual {fmt(base.value, 'pct')} for the journey; going back there goes with {cost}."
        )
        out.append(Sentence(text=text, metric="friction.score", refs=[score, low, high, base, *cost_refs]))
    return out


def _cost(src: Source, where: dict[str, str]) -> tuple[list[Ref], str]:
    """El costo significativo (todo el IC bajo 0), en puntos de meta si lo hay y si no en pasos, dicho en positivo."""
    pts_high = src.ref("friction.cost_pts_ci_high", **where).value
    unit = "pts" if pts_high is not None and pts_high < 0 else "steps"
    refs = [src.ref(f"friction.cost_{unit}{k}", **where) for k in ("", "_ci_low", "_ci_high")]
    value, low, high = (r.value for r in refs)
    kind, words = ("num", "fewer points of success") if unit == "pts" else ("steps", "fewer steps")
    return refs, f"{fmt(-value, kind)} {words} afterwards (95% CI {fmt(-high, kind)}–{fmt(-low, kind)})"


def _stuck_kpi(src: Source) -> Kpi:
    friction = src.ref("friction.pages_by_reading", **EVERYONE, friction_reading="friction")
    exploring = src.ref("friction.pages_by_reading", **EVERYONE, friction_reading="navigation")
    pages = src.ref("friction.pages_by_reading", **EVERYONE)
    return Kpi(
        key="friction.pages_by_reading",
        label="Pages with possible friction",
        value=friction.value,
        display=fmt(friction.value, "int"),
        sub=f"of {fmt(pages.value, 'int')} pages; {fmt(exploring.value, 'int')} more where people go back to explore",
        refs=[friction, exploring, pages],
    )


def _stuck(src: Source) -> Card:
    rows: list[dict[str, object]] = []
    refs: list[Ref] = []
    for state, reading in _readings(src).head(MAX_STUCK).select("state", "friction_reading").iter_rows():
        where = {**EVERYONE, "state": state}
        score, low, high = (src.ref(f"friction.{k}", **where) for k in ("score", "ci_low", "ci_high"))
        refs += [score, low, high]
        tag, tone = READINGS[reading]
        display = f"{fmt(score.value, 'pct')} go back · {fmt((low.value, high.value), 'ci')}"
        rows.append({"label": state, "value": score.value, "display": display, "tag": tag, "tone": tone})
    elements = [Element(type="bars", data={"rows": rows}, refs=refs)] if rows else []
    elements.append(Element(type="note", data={"text": _stuck_note(bool(rows))}))
    return Card(key="friction.pages_by_reading", title="Where people get stuck",
                subtitle="Pages where people go back more than usual", elements=elements)  # fmt: skip


def _stuck_note(any_rows: bool) -> str:
    if not any_rows:
        return "No content page has people going back more than usual."
    return ("Possible friction: going back goes with less success afterwards. Exploring: going back with no "
            "measurable cost. Bars: share of arrivals that go back.")  # fmt: skip


def _next(src: Source) -> Card:
    return _from_pages(src) if src.journey.config.primary_goal() else _after_start(src)


def _from_pages(src: Source) -> Card:
    steps = src.tables["step_metrics"].filter((pl.col("segment") == ALL) & ~pl.col("is_structural"))
    top = steps.filter(pl.col("state") != "_MISSING").sort(["sessions", "state"], descending=[True, False])
    rows: list[dict[str, object]] = []
    refs: list[Ref] = []
    for state in top["state"].head(MAX_PAGES):
        ref = src.ref("friction.p_goal", **EVERYONE, state=state)
        refs.append(ref)
        rows.append({"label": state, "value": ref.value, "display": fmt(ref.value, "pct")})
    elements = [
        Element(type="note", data={"text": "Chance of reaching the goal from each of the most visited pages."}),
        Element(type="bars", data={"rows": rows}, refs=refs),
    ]
    if "funnel_summary" in src.tables:
        elements.append(_funnels(src))
    return Card(key="friction.p_goal", title="What happens from each page",
                subtitle="How many go on to the goal, and how many finish each process", elements=elements)  # fmt: skip


def _funnels(src: Source) -> Element:
    rows: list[dict[str, object]] = []
    refs: list[Ref] = []
    funnels = src.tables["funnel_summary"].filter(pl.col("segment") == ALL)
    for funnel, entry, done in funnels.select("funnel", "entry_node", "complete_node").sort("funnel").iter_rows():
        rate = src.ref("friction.funnel_completed", **EVERYONE, funnel=funnel)
        started = src.ref("friction.funnel_started", **EVERYONE, funnel=funnel)
        refs += [rate, started]
        display = f"{fmt(rate.value, 'pct')} of {fmt(started.value, 'int')}"
        rows.append({"label": f"{entry} → {done}", "value": rate.value, "display": display})
    return Element(type="bars", data={"rows": rows}, refs=refs)


def _after_start(src: Source) -> Card:
    start = src.journey.config.sessions.start_at
    if not start:
        steps = src.tables["step_metrics"].filter(pl.col("segment") == ALL)
        start = steps.sort(["entries", "state"], descending=[True, False])["state"].head(1).to_list()
    moves = src.tables["edges"].filter((pl.col("segment") == ALL) & pl.col("src").is_in(start))
    top = moves.sort(["prob", "src", "dst"], descending=[True, False, False]).head(MAX_PAGES)
    rows: list[dict[str, object]] = []
    refs: list[Ref] = []
    for origin, dst in top.select("src", "dst").iter_rows():
        ref = src.ref("friction.edge_prob", **EVERYONE, src=origin, dst=dst)
        refs.append(ref)
        label = dst if len(start) == 1 else f"{origin} → {dst}"
        rows.append({"label": label, "value": ref.value, "display": fmt(ref.value, "pct")})
    return Card(key="friction.edge_prob", title="What happens from each page",
                subtitle=f"Where people go next from {', '.join(start)}",
                elements=[Element(type="bars", data={"rows": rows}, refs=refs)])  # fmt: skip
