"""Página resumida del marco de etapas (JA-51, spec 06 §4–§5, spec 07 §4.1): "Do people move from uncertainty to an
informed decision?" (D9 de la tanda 07). Solo en journeys con marco; todo en `ALL`.

KPIs: el % que llega a la acción siguiente (con su Wilson y el rango entre etapas de entrada con base suficiente), las
visitas en el marco y "¿llegan más lejos cuando vuelven?" (`framework_returns`).

"What we see": las etapas de entrada y los modos de asistencia cuyo IC de llegada queda entero sobre o bajo el de la
base (la primera etapa; `content`), y la vuelta.

Tarjetas: (1) acción siguiente por etapa de entrada, con los cuidados de lectura (spec 06 §5); (2) estados del
consumidor y tipos de journey; (3) modos de asistencia: % de visitas, % que llega y % que vuelve.
"""

from __future__ import annotations

from collections.abc import Callable

from ja.config.models import FrameworkConfig
from ja.framework.types import TYPES
from ja.framework.views import MODES, states_in_order
from ja.friction.groups import ALL
from ja.reports.fmt import fmt, plural
from ja.reports.model import Block, Card, Element, Kpi, Ref, Report, Sentence
from ja.reports.page import FOOT, Source

ALL_GROUP = {"segment": ALL, "segment_value": ALL}
MODE_LABELS = {"content": "Content only", "assistant": "Assistant only", "hybrid": "Content and assistant",
               "none": "Neither"}  # fmt: skip
CAUTIONS = (
    "A short visit or leaving the site is not necessarily bad: someone who knows the topic may settle it in one page, "
    "and leaving for an official resource can be a success. "
    "A visit that starts at the next action counts as reaching it."
)


def framework_page(src: Source) -> Report | None:
    fw = src.journey.config.framework
    if fw is None or "framework_summary" not in src.tables:
        return None
    action = ", ".join(fw.next_action_nodes)
    return Report.model_validate(
        {
            "schema": "ja-report/1",
            "header": src.header("framework", [*src.context()[:3], f"Next action: {action}"]),
            "kpis": [_reach_kpi(src, fw), _inside_kpi(src), _returns_kpi(src)],
            "see": _see(src, fw),
            "blocks": [
                Block(layout="full", cards=[_by_entry(src, fw)]),
                Block(layout="pair", cards=[_where(src, fw), _modes(src)]),
            ],
            "foot": FOOT,
        }
    )


def _rate(src: Source, view: str, category: str) -> tuple[Ref, Ref, Ref, Ref]:
    """(tasa, IC bajo, IC alto, base) de una fila de `framework_summary` en `ALL`."""
    where = {**ALL_GROUP, "view": view, "category": category}
    return (src.ref("framework.share", **where), src.ref("framework.ci_low", **where),
            src.ref("framework.ci_high", **where), src.ref("framework.base", **where))  # fmt: skip


def _ci(low: Ref, high: Ref) -> str:
    return fmt((low.value, high.value), "ci")


def _enough(src: Source, view: str, category: str) -> bool:
    rows = src.tables["framework_summary"]
    row = rows.filter((rows["segment"] == ALL) & (rows["view"] == view) & (rows["category"] == category))
    return row.height == 1 and not row["low_confidence"].item() and row["share"].item() is not None


def _reach_kpi(src: Source, fw: FrameworkConfig) -> Kpi:
    rate, low, high, _ = _rate(src, "consumer_state", fw.next_action_state)
    refs, sub = [rate, low, high], f"of visits that touch the topic; {_ci(low, high)}"
    stages = [s for s in fw.stages if _enough(src, "next_action_by_entry_stage", s)]
    if len(stages) > 1:
        by = {s: _rate(src, "next_action_by_entry_stage", s)[0] for s in stages}
        lo, hi = min(stages, key=lambda s: by[s].value), max(stages, key=lambda s: by[s].value)
        sub += f"; by entry stage from {fmt(by[lo].value, 'pct')} ({lo}) to {fmt(by[hi].value, 'pct')} ({hi})"
        refs += [by[lo], by[hi]]
    return Kpi(key="framework.share", label="Reach the next action", value=rate.value,
               display=fmt(rate.value, "pct"), sub=sub, refs=refs)  # fmt: skip


def _inside_kpi(src: Source) -> Kpi:
    where = {**ALL_GROUP, "view": "in_framework", "category": "in_framework"}
    inside, share = src.ref("framework.sessions", **where), src.ref("framework.share", **where)
    return Kpi(key="framework.sessions", label="Visits that touch the topic", value=inside.value,
               display=fmt(inside.value, "int"), sub=f"{fmt(share.value, 'pct')} of all visits in the window",
               refs=[inside, share])  # fmt: skip


def _returns_kpi(src: Source) -> Kpi:
    share, low, high, users = (src.ref(f"framework.returns_{k}", **ALL_GROUP) for k in ("share", "ci_low", "ci_high",
                                                                                        "users"))  # fmt: skip
    return Kpi(key="framework.returns_share", label="Come back and get further", value=share.value,
               display=fmt(share.value, "pct"),
               sub=f"of {plural(users.value, 'person', 'people')} who came back without the next action on their first "
               f"visit; {_ci(low, high)}", refs=[share, low, high, users])  # fmt: skip


def _compare(src: Source, view: str, base: str, others: list[str], name: Callable[[str], str]) -> list[Sentence]:
    """Categorías cuyo IC de llegada queda entero sobre o bajo el de `base`."""
    if not _enough(src, view, base):
        return []
    b_rate, b_low, b_high, _ = _rate(src, view, base)
    out: list[Sentence] = []
    for category in others:
        if not _enough(src, view, category):
            continue
        rate, low, high, n = _rate(src, view, category)
        side = "above" if low.value > b_high.value else "below" if high.value < b_low.value else None
        if side:
            this = f"{fmt(rate.value, 'pct')} reach the next action ({_ci(low, high)})"
            that = f"{_lower(name(base))} ({fmt(b_rate.value, 'pct')}, {_ci(b_low, b_high)})"
            text = f"{name(category)} ({plural(n.value, 'visit')}): {this}, {side} {that}."
            out.append(Sentence(text=text, metric="framework.share", refs=[rate, low, high, n, b_rate, b_low, b_high]))
    return out


def _lower(text: str) -> str:
    """Primera letra en minúscula: "Content only" → "content only"; los nombres de etapa siguen igual."""
    return text[:1].lower() + text[1:]


def _see(src: Source, fw: FrameworkConfig) -> list[Sentence]:
    stages = list(fw.stages)
    out = _compare(
        src,
        "next_action_by_entry_stage",
        stages[0],
        stages[1:],
        lambda s: f"Starting at {s}" if s != stages[0] else f"Those starting at {s}",
    )
    out += _compare(src, "next_action_by_assist_mode", "content", ["hybrid", "assistant"], lambda m: MODE_LABELS[m])
    return out[:4]


def _by_entry(src: Source, fw: FrameworkConfig) -> Card:
    rows: list[dict[str, object]] = []
    refs: list[Ref] = []
    for stage in fw.stages:
        rate, low, high, n = _rate(src, "next_action_by_entry_stage", stage)
        refs += [rate, low, high, n]
        small = not _enough(src, "next_action_by_entry_stage", stage)
        display = f"{fmt(rate.value, 'pct')} · {_ci(low, high)} · {plural(n.value, 'visit')}"
        rows.append({"label": stage, "value": rate.value, "display": display, "tag": "small" if small else None,
                     "tone": "mute"})  # fmt: skip
    small_note = "Small: fewer visits than the minimum to read a group."
    notes = [Element(type="note", data={"text": t}) for t in ([small_note] if any(r["tag"] for r in rows) else [])]
    notes.append(Element(type="note", data={"text": CAUTIONS}))
    return Card(key="framework.share", title="Next action by entry stage",
                subtitle="Share of visits that reach the next action, by the first stage they read",
                elements=[Element(type="bars", data={"rows": rows}, refs=refs), *notes])  # fmt: skip


def _shares(src: Source, view: str, categories: list[str]) -> Element:
    rows: list[dict[str, object]] = []
    refs: list[Ref] = []
    for category in categories:
        rate, low, high, _ = _rate(src, view, category)
        refs += [rate, low, high]
        rows.append({"label": category, "value": rate.value, "display": f"{fmt(rate.value, 'pct')} · {_ci(low, high)}"})
    return Element(type="bars", data={"rows": rows}, refs=refs)


def _where(src: Source, fw: FrameworkConfig) -> Card:
    return Card(key="framework.share", title="Where visits end up",
                subtitle="Share of visits in the topic, by the furthest state they reach and by journey type",
                elements=[_shares(src, "consumer_state", states_in_order(fw)),
                          Element(type="text", data={"text": "Journey type"}),
                          _shares(src, "journey_type", list(TYPES))])  # fmt: skip


def _modes(src: Source) -> Card:
    rows: list[dict[str, object]] = []
    refs: list[Ref] = []
    for mode in MODES:
        cells: list[str] = []
        for view in ("assist_mode", "next_action_by_assist_mode", "return_by_assist_mode"):
            rate, low, high, _ = _rate(src, view, mode)
            refs += [rate, low, high]
            cells.append(f"{fmt(rate.value, 'pct')} · {_ci(low, high)}")
        rows.append({"label": MODE_LABELS[mode], "displays": cells})
    names = ["Share of visits", "Reach the next action", "Come back"]
    goal = next((g for g in src.journey.config.goals if g.type == "return"), None)
    back = goal.label if goal else "Comes back within 30 days"
    note = f"Come back: {back.lower()}, among visits that can still be observed."
    return Card(key="framework.share", title="Content and the assistant",
                subtitle="Visits by how they used the topic's content and its assistant",
                elements=[Element(type="pairs", data={"label": "Visits", "names": names, "rows": rows}, refs=refs),
                          Element(type="note", data={"text": note})])  # fmt: skip
