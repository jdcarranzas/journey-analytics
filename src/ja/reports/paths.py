"""Página resumida de Paths (JA-45, spec 07 §4.1): "Which routes and pages go hand in hand with success?".

Meta de la página (D9): la primaria si existe; si no, la primera `return`. Todo en `ALL`.

1. Rutas que rinden mejor o peor: las rutas elegibles más transitadas (`path_summary`), con volumen, tasa con IC y
   etiqueta `better` / `similar` / `worse` contra `base_rate`.
2. Páginas que ayudan: crédito de contenido (`content_share`) junto a "solo la última página" (`last_touch_content`) y
   el crédito por alcance (`removal_effect_per_reach`), con el IC del removal effect donde hay bootstrap
   (`attribution`).
3. Segundo resultado: el retorno a 30 días por grupo (`base_rate` de la meta `return` en `path_summary`, con
   `visit_type` y `achieved_primary_goal`; D8 de la tanda 05).
"""

from __future__ import annotations

import polars as pl

from ja.config.models import GoalConfig
from ja.friction.groups import ALL
from ja.reports.catalog import Scalar
from ja.reports.fmt import fmt
from ja.reports.labels import group_label
from ja.reports.model import Block, Card, Element, Kpi, Ref, Report, Sentence
from ja.reports.page import FOOT, Source

TOP_VOLUME = 5
MAX_ROUTES = 8
MAX_PAGES = 6
TONES = {"worse": "bad", "better": "ok", "similar": "mute"}
RETURN_GROUPS = ("visit_type", "achieved_primary_goal")


def page_goal(src: Source) -> GoalConfig | None:
    goals = src.journey.config.goals
    return src.journey.config.primary_goal() or next((g for g in goals if g.type == "return"), None)


def paths_page(src: Source) -> Report | None:
    goal = page_goal(src)
    if goal is None or "path_summary" not in src.tables:
        return None
    where = {"segment": ALL, "segment_value": ALL, "goal": goal.name}
    cards = [_routes(src, where, goal)]
    if "attribution" in src.tables:
        cards.append(_pages(src, where))
    second = _returns(src)
    blocks = [Block(layout="full", cards=cards[:1])]
    blocks.append(Block(layout="pair", cards=[*cards[1:], *([second] if second else [])]))
    return Report.model_validate(
        {
            "schema": "ja-report/1",
            "header": src.header("paths", [*src.context(), f"Routes and pages measured against: {goal.label}"]),
            "kpis": [_kpi(src, where)],
            "see": _see(src, where, _reach(goal)),
            "blocks": [b for b in blocks if b.cards],
            "foot": FOOT,
        }
    )


def _ranked(src: Source, goal: str) -> pl.DataFrame:
    """Rutas elegibles de `ALL` por volumen (sin "funnel only", que no tiene `volume_rank`)."""
    rows = src.tables["path_summary"].filter(
        (pl.col("segment") == ALL) & (pl.col("goal") == goal) & pl.col("eligible") & pl.col("volume_rank").is_not_null()
    )
    return rows.sort("volume_rank")


def _kpi(src: Source, where: dict[str, str]) -> Kpi:
    """Spec 05 §1.1: "X de las 5 rutas más transitadas rinden peor que el promedio"; solo cuentan las elegibles."""
    ranks: list[Scalar] = list(range(1, TOP_VOLUME + 1))
    top: dict[str, Scalar | list[Scalar]] = {**where, "volume_rank": ranks, "eligible": True}
    worse, eligible = src.ref("paths.routes", **top, efficiency_tier="worse"), src.ref("paths.routes", **top)
    base = src.ref("paths.base_rate", **where)
    return Kpi(
        key="paths.routes",
        label=f"Of the {TOP_VOLUME} most used routes, how many perform worse than average",
        value=worse.value,
        display=f"{fmt(worse.value, 'int')} of {fmt(eligible.value, 'int')}",
        sub=f"routes with enough volume; whole 95% CI below the {fmt(base.value, 'pct')} average for all routes",
        refs=[worse, eligible, base],
    )


def _route_refs(src: Source, where: dict[str, str], key: str) -> tuple[Ref, Ref, Ref, Ref]:
    route = {**where, "path_key": key}
    rate, low, high, sessions = (
        src.ref(f"paths.route_{k}", **route) for k in ("rate", "ci_low", "ci_high", "sessions")
    )
    return rate, low, high, sessions


def _routes(src: Source, where: dict[str, str], goal: GoalConfig) -> Card:
    rows: list[dict[str, object]] = []
    refs: list[Ref] = []
    for key, tier in _ranked(src, goal.name).head(MAX_ROUTES).select("path_key", "efficiency_tier").iter_rows():
        rate, low, high, sessions = _route_refs(src, where, key)
        refs += [rate, low, high, sessions]
        display = (
            f"{fmt(rate.value, 'pct')} · {fmt((low.value, high.value), 'ci')} · {fmt(sessions.value, 'int')} sessions"
        )
        rows.append({"label": key, "value": rate.value, "display": display, "tag": tier, "tone": TONES.get(tier)})
    note = "Most used routes with enough volume; tag: the whole 95% CI above (better) or below (worse) the average."
    return Card(key="paths.route_rate", title="Routes that work better or worse",
                subtitle=f"Share of sessions on each route that {_reach(goal)}",
                elements=[Element(type="bars", data={"rows": rows}, refs=refs),
                          Element(type="note", data={"text": note})])  # fmt: skip


def _pages(src: Source, where: dict[str, str]) -> Card:
    credit = src.tables["attribution"].filter(
        (pl.col("segment") == ALL) & (pl.col("goal") == where["goal"]) & pl.col("is_content")
    )
    top = credit.sort(["removal_effect_per_reach", "state"], descending=[True, False]).head(MAX_PAGES)
    rows: list[dict[str, object]] = []
    refs: list[Ref] = []
    for state in top["state"]:
        page = {**where, "state": state}
        share, last, reach, effect, low, high = (
            src.ref(f"paths.{k}", **page)
            for k in ("content_share", "last_touch_content", "per_reach", "removal_effect", "re_low", "re_high")
        )
        refs += [share, last, reach, effect, low, high]
        ci = fmt((low.value, high.value), "ci") if low.value is not None else "no interval (small group)"
        rows.append({
            "label": state,
            "values": [share.value, last.value, reach.value],
            "displays": [fmt(share.value, "pct"), fmt(last.value, "pct"), f"{fmt(reach.value, 'steps')}×",
                         f"{fmt(effect.value, 'pct')} · {ci}"],
        })  # fmt: skip
    names = ["Credit", "Last page only", "Credit per visit", "Removal effect"]
    note = (
        "Credit: share of the success the page carries among content pages. Last page only: the same if only the last "
        "page counted. Credit per visit: removal effect over the share of sessions that visit the page."
    )
    return Card(key="paths.per_reach", title="Pages that help",
                subtitle="Content pages ranked by credit per visit",
                elements=[Element(type="pairs", data={"label": "Page", "names": names, "rows": rows}, refs=refs),
                          Element(type="note", data={"text": note})])  # fmt: skip


def _returns(src: Source) -> Card | None:
    goal = next((g for g in src.journey.config.goals if g.type == "return"), None)
    if goal is None:
        return None
    summary = src.tables["path_summary"].filter(pl.col("goal") == goal.name)
    groups = summary.filter(pl.col("segment").is_in([ALL, *RETURN_GROUPS])).select("segment", "segment_value").unique()
    rows: list[dict[str, object]] = []
    refs: list[Ref] = []
    for segment, value in groups.sort(pl.col("segment") != ALL, "segment", "segment_value").iter_rows():
        ref = src.ref("paths.base_rate", segment=segment, segment_value=value, goal=goal.name)
        refs.append(ref)
        label = "All sessions" if segment == ALL else group_label(segment, value)
        rows.append({"label": label, "value": ref.value, "display": fmt(ref.value, "pct")})
    return Card(key="paths.base_rate", title="Second outcome: coming back",
                subtitle=f"{goal.label}: share of sessions, by group",
                elements=[Element(type="bars", data={"rows": rows}, refs=refs)])  # fmt: skip


def _reach(goal: GoalConfig) -> str:
    return f"reach {goal.label}" if goal.type == "reaches_node" else f"come back within {goal.days} days"


def _see(src: Source, where: dict[str, str], reach: str) -> list[Sentence]:
    """Las rutas `worse` y `better` más transitadas, con su IC contra el promedio (D7)."""
    out: list[Sentence] = []
    ranked = _ranked(src, where["goal"]).filter(pl.col("efficiency_tier").is_in(["worse", "better"]))
    base = src.ref("paths.base_rate", **where)
    for key, tier in ranked.head(3).select("path_key", "efficiency_tier").iter_rows():
        rate, low, high, sessions = _route_refs(src, where, key)
        side = "below" if tier == "worse" else "above"
        text = (
            f"Route {key} ({fmt(sessions.value, 'int')} sessions): {fmt(rate.value, 'pct')} {reach} "
            f"({fmt((low.value, high.value), 'ci')}), {side} the {fmt(base.value, 'pct')} average for all routes."
        )
        out.append(Sentence(text=text, metric="paths.route_rate", refs=[rate, low, high, sessions, base]))
    return out
