""" "Vs the previous week" en los KPIs (JA-55, D8 de la tanda 07; spec 07 §2 y §4.1).

Si `history/` tiene una foto de una semana anterior, cada KPI suma a su `sub` el valor de esa foto, con su `ref` a
`prev.<key>` (la misma métrica leída de `history/`). Una tasa con intervalo se dice "up" o "down" solo si los intervalos
de las dos semanas no se tocan; si se tocan, "about the same" (principio 3 de la spec 00). Sin semana anterior, o si la
métrica no tiene foto, el KPI queda igual.
"""

from __future__ import annotations

from ja.reports.catalog import CatalogError, Scalar, metric
from ja.reports.fmt import fmt
from ja.reports.model import Kpi, Ref
from ja.reports.page import Source

# KPIs que salen de un resumen sin foto: su número equivalente en `eda_data_card`, que sí la tiene.
SNAPSHOT_SOURCE: dict[str, tuple[str, dict[str, Scalar]]] = {
    "explore.sessions": ("explore.check_value", {"check": "sessions"}),
    "explore.pages_for_80pct": ("explore.check_value", {"check": "states_for_80pct_sessions"}),
}
CI: dict[str, tuple[str, str]] = {
    "friction.goal_rate": ("friction.goal_ci_low", "friction.goal_ci_high"),
    "friction.multipage_rate": ("friction.multipage_ci_low", "friction.multipage_ci_high"),
    "framework.share": ("framework.ci_low", "framework.ci_high"),
    "framework.returns_share": ("framework.returns_ci_low", "framework.returns_ci_high"),
}


def _prev(src: Source, key: str, where: dict[str, Scalar | list[Scalar]]) -> Ref | None:
    if f"history/{metric(key).table}" not in src.tables:
        return None
    try:
        ref = src.ref(f"prev.{key}", **where, as_of_date=src.previous)
    except CatalogError:  # el grupo o la fila no existía esa semana
        return None
    return ref if ref.value is not None else None


def with_previous(src: Source, kpi: Kpi) -> Kpi:
    if src.previous is None:
        return kpi
    key, where = SNAPSHOT_SOURCE.get(kpi.key, (kpi.key, kpi.refs[0].where))
    before = _prev(src, key, dict(where))
    if before is None:
        return kpi
    kind = metric(kpi.key).fmt
    shown = fmt(before.value, "int" if kind == "text" else kind)
    refs = [before]
    text = f"previous week: {shown}"
    if kpi.key in CI:
        low, high = CI[kpi.key]
        now = [src.ref(k, **where) for k in (low, high)]
        then = [_prev(src, k, dict(where)) for k in (low, high)]
        if all(r is not None and r.value is not None for r in [*now, *then]):
            refs += [*now, *[r for r in then if r is not None]]
            (n_low, n_high), (p_low, p_high) = (r.value for r in now), (r.value for r in then if r is not None)
            side = "up from" if n_low > p_high else "down from" if n_high < p_low else None
            text = f"{side} {shown} the previous week" if side else f"about the same as the previous week ({shown})"
    return kpi.model_copy(update={"sub": f"{kpi.sub}; {text}", "refs": [*kpi.refs, *refs]})
