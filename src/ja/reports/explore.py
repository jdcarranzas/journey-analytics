"""Página resumida de Explore (JA-43, spec 07 §4.1): "Can we trust the data, and who visits?".

1. Tráfico y tendencia: sesiones por día contra el nivel esperado, con los días inusuales y faltantes (`eda_daily`).
2. Salud de los datos: "Data OK" o "N checks to review" (`eda_data_card`, `warn` y `fail`).
3. Qué miran y quién visita: las páginas que cubren el 80 % de las visitas (`eda_state_stability`) y el mix de segmentos
   (`segment_coverage` de `step_metrics`, sesiones de la ventana).

"What we see": hasta 4 hallazgos de `eda_findings` en su orden de lectura, sin los de calidad (ya están en la tarjeta 2)
ni el de contexto (ya está en el encabezado) (D7).
"""

from __future__ import annotations

import polars as pl

from ja.reports.catalog import Scalar
from ja.reports.fmt import Kind, fmt
from ja.reports.model import Block, Card, Element, Kpi, Ref, Report, Sentence
from ja.reports.page import FOOT, Source

MAX_SEE = 4
SKIP_FINDINGS = ("quality", "context")
UNITS: dict[str, Kind] = {"pct": "percent", "ratio": "steps"}  # el resto son conteos (días, páginas, sesiones…)


def explore_page(src: Source) -> Report:
    start, end = src.ref("explore.window_start"), src.ref("explore.window_end")
    days, sessions, users = src.ref("explore.window_days"), src.ref("explore.sessions"), src.ref("explore.users")
    context = [
        f"Window: {fmt(days.value, 'int')} days, {start.value} to {end.value}",
        f"{fmt(sessions.value, 'int')} sessions from {fmt(users.value, 'int')} users",
        src.starts(),
        src.success(),
    ]
    return Report.model_validate(
        {
            "schema": "ja-report/1",
            "header": src.header("explore", context),
            "kpis": _kpis(src),
            "see": _see(src),
            "blocks": [
                Block(layout="full", cards=[_traffic(src)]),
                Block(layout="pair", cards=[_health(src), _who(src)]),
            ],
            "foot": FOOT,
        }
    )


def _kpis(src: Source) -> list[Kpi]:
    sessions, per_day = src.ref("explore.sessions"), src.ref("explore.avg_daily_sessions")
    unusual, missing = (
        src.ref("explore.unusual_days", is_anomalous=True),
        src.ref("explore.unusual_days", is_missing=True),
    )
    review = src.ref("explore.checks", status=["warn", "fail"])
    checks = src.ref("explore.checks", status=["ok", "warn", "fail"])
    pages, distinct = src.ref("explore.pages_for_80pct"), src.ref("explore.distinct_pages")
    return [
        Kpi(
            key="explore.sessions",
            label="Sessions in the window",
            value=sessions.value,
            display=fmt(sessions.value, "int"),
            sub=f"{fmt(per_day.value, 'num')} a day; {fmt(unusual.value, 'int')} unusual and "
            f"{fmt(missing.value, 'int')} missing day(s) vs the expected level",
            refs=[sessions, per_day, unusual, missing],
        ),
        Kpi(
            key="explore.checks",
            label="Data checks to review",
            value=review.value,
            display=fmt(review.value, "int"),
            sub=f"of {fmt(checks.value, 'int')} checks with a warn or fail level",
            refs=[review, checks],
        ),
        Kpi(
            key="explore.pages_for_80pct",
            label="Pages that cover 80% of visits",
            value=pages.value,
            display=fmt(pages.value, "int"),
            sub=f"of {fmt(distinct.value, 'int')} pages seen in the window",
            refs=[pages, distinct],
        ),
    ]


def _see(src: Source) -> list[Sentence]:
    findings = src.tables["eda_findings"].filter(~pl.col("category").is_in(SKIP_FINDINGS)).head(MAX_SEE)
    out: list[Sentence] = []
    for finding_id in findings["finding_id"]:
        ref = src.ref("explore.finding", finding_id=finding_id)
        out.append(Sentence(text=ref.value, metric="explore.finding", refs=[ref]))
    return out


def _traffic(src: Source) -> Card:
    dates, sessions, expected = (
        src.ref(k) for k in ("explore.daily_dates", "explore.daily_sessions", "explore.daily_expected")
    )
    marks = src.ref("explore.daily_dates", is_anomalous=True)
    missing = src.ref("explore.daily_dates", is_missing=True)
    x = [str(d) for d in dates.value]
    chart = Element(
        type="chart",
        data={
            "x_name": "Day",
            "x": x,
            "series": [
                {"name": "Sessions", "values": sessions.value, "displays": [fmt(v, "int") for v in sessions.value]},
                {
                    "name": "Expected level",
                    "values": expected.value,
                    "displays": [fmt(v, "num") for v in expected.value],
                },
            ],
            "marks": [str(d) for d in [*marks.value, *missing.value]],
        },
        refs=[dates, sessions, expected, marks, missing],
    )
    note = Element(type="note", data={"text": "Dots: unusual or missing days against the expected level."})
    return Card(
        key="explore.daily_sessions",
        title="Traffic and trend",
        subtitle="Sessions per day vs the expected level",
        elements=[chart, note],
    )


def _health(src: Source) -> Card:
    card = src.tables["eda_data_card"].filter(pl.col("status").is_in(["warn", "fail"]))
    fails = card.filter(pl.col("status") == "fail").height
    rows: list[dict[str, object]] = []
    refs: list[Ref] = []
    for check, unit, status in card.select("check", "unit", "status").iter_rows():
        ref = src.ref("explore.check_value", check=check)
        refs.append(ref)
        rows.append({"label": check, "status": status, "display": fmt(ref.value, UNITS.get(unit, "num"))})
    status = "fail" if fails else "warn" if rows else "ok"
    headline = (
        "Data OK" if not rows else f"{len(rows)} checks to review" + (f" ({fails} at fail level)" if fails else "")
    )
    return Card(
        key="explore.checks",
        title="Data health",
        subtitle="Checks at or above their warn or fail level",
        elements=[Element(type="health", data={"status": status, "headline": headline, "rows": rows}, refs=refs)],
    )


def _who(src: Source) -> Card:
    n = int(src.ref("explore.pages_for_80pct").value)
    ranked = src.tables["eda_state_stability"].sort(["overall_session_share", "state"], descending=[True, False])
    pages: list[str] = ranked["state"].head(n).to_list()
    shares = src.ref("explore.page_session_share", state=list[Scalar](pages))
    by_page = dict(zip(sorted(pages), shares.value, strict=True))
    bars = Element(
        type="bars",
        data={"rows": [{"label": p, "value": by_page[p], "display": fmt(by_page[p], "pct")} for p in pages]},
        refs=[shares],
    )
    elements = [Element(type="note", data={"text": "Share of sessions that visit each page."}), bars]
    coverage = src.tables["segment_coverage"].filter(pl.col("analysis") == "step_metrics")
    total = src.ref("explore.sessions").value
    for segment in sorted(set(coverage["segment"]) - {"ALL"}):
        values = sorted(coverage.filter(pl.col("segment") == segment)["segment_value"].to_list())
        counts = src.ref("explore.segment_sessions", analysis="step_metrics", segment=segment)
        rows = [
            {"label": v, "value": c, "display": f"{fmt(c, 'int')} ({fmt(c / total, 'pct')})"}
            for v, c in zip(values, counts.value, strict=True)
        ]
        elements += [
            Element(type="text", data={"text": f"Sessions by {segment}"}),
            Element(type="bars", data={"rows": rows}, refs=[counts]),
        ]
    return Card(
        key="explore.page_session_share",
        title="What they look at and who visits",
        subtitle=f"The {n} pages that cover 80% of visits, and the segment mix",
        elements=elements,
    )
