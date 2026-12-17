"""Verdad plantada: efectos conocidos (spec 08 §2.1) con lo observado en las sesiones limpias."""

from __future__ import annotations

from collections import Counter
from datetime import timedelta
from statistics import median
from typing import Any

from ja.harness.synthetic.simulate import DAY, Calendar, Session
from ja.harness.synthetic.specs import BounceEffect, JourneySpec

RETURN_DAYS = 30


def _rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 6) if denominator else None


def _returned(sessions: list[Session]) -> list[bool]:
    """¿La siguiente sesión del mismo usuario empieza dentro de 30 días desde el fin de ésta?"""
    out: list[bool] = []
    for i, s in enumerate(sessions):
        nxt = sessions[i + 1] if i + 1 < len(sessions) else None
        out.append(nxt is not None and nxt.user == s.user and nxt.start - s.end <= RETURN_DAYS * DAY)
    return out


def _booster(spec: JourneySpec, sessions: list[Session]) -> dict[str, Any] | None:
    if spec.booster is None:
        return None
    with_page = [s for s in sessions if spec.booster in s.steps]
    without = [s for s in sessions if spec.booster not in s.steps]
    rate_with = _rate(sum(s.achieved for s in with_page), len(with_page))
    rate_without = _rate(sum(s.achieved for s in without), len(without))
    ratio = round(rate_with / rate_without, 3) if rate_with and rate_without else None
    return {
        "id": "goal_booster",
        "page": spec.booster,
        "expect": (
            "mayor p_goal entre las páginas de contenido (step_metrics, ALL) y mayor removal_effect_per_reach "
            "entre las de contenido (attribution, ALL, meta primaria)"
        ),
        "observed": {
            "sessions_with_page": len(with_page),
            "goal_rate_with_page": rate_with,
            "goal_rate_without_page": rate_without,
            "ratio": ratio,
        },
    }


def _bounce(effect: BounceEffect | None, sessions: list[Session]) -> dict[str, Any] | None:
    if effect is None:
        return None
    arrivals = sum(s.arrivals.get(effect.page, 0) for s in sessions)
    bounces = sum(s.bounces.get(effect.page, 0) for s in sessions)
    if effect.costly:
        kind, expect = "friction_with_cost", "friction_reading = friction ('Posible fricción')"
        mechanism = f"tras volver al origen, la sesión sale {effect.exit_factor:g}× más y el embudo baja a 0.3×"
    else:
        kind, expect = "backtrack_without_cost", "friction_reading = navigation ('Explorando')"
        mechanism = "vuelve al origen sin cambiar el resto de la sesión"
    return {
        "id": kind,
        "page": effect.page,
        "expect": expect,
        "mechanism": mechanism,
        "planted_p_back": effect.p_back,
        "observed": {
            "arrivals": arrivals,
            "bounce_backs": bounces,
            "bounce_back_rate": _rate(bounces, arrivals),
        },
    }


def _drift(spec: JourneySpec, sessions: list[Session], cal: Calendar) -> dict[str, Any] | None:
    drift = spec.drift
    if drift is None:
        return None
    per_week: Counter[int] = Counter()
    for s in sessions:
        moves = sum(1 for a, b in zip(s.steps, s.steps[1:], strict=False) if (a, b) == (drift.src, drift.dst))
        per_week[(s.start // DAY) // 7] += moves
    week = drift.week_offset // 7
    others = [v for k, v in per_week.items() if k != week]
    return {
        "id": "drift_week",
        "week_start": (cal.base_date + timedelta(days=drift.week_offset)).isoformat(),
        "src": drift.src,
        "dst": drift.dst,
        "expect": "is_drift_week = true esa semana (link nuevo src → dst)",
        "observed": {
            "transitions_that_week": per_week[week],
            "median_other_weeks": median(others) if others else 0,
        },
    }


def _calendar_effects(sessions: list[Session], cal: Calendar) -> list[dict[str, Any]]:
    per_day: Counter[int] = Counter(s.start // DAY for s in sessions)
    typical = median(per_day[d] for d in range(cal.n_days) if d not in (cal.spike_day, cal.missing_day))
    return [
        {
            "id": "spike_day",
            "date": (cal.base_date + timedelta(days=cal.spike_day)).isoformat(),
            "expect": "día inusual (is_anomalous) por pico de tráfico",
            "observed": {"sessions": per_day[cal.spike_day], "median_daily_sessions": typical},
        },
        {
            "id": "missing_day",
            "date": (cal.base_date + timedelta(days=cal.missing_day)).isoformat(),
            "expect": "día faltante (is_missing); missing_days = 1",
            "observed": {"sessions": per_day[cal.missing_day]},
        },
    ]


def _worse_route(spec: JourneySpec, sessions: list[Session]) -> dict[str, Any] | None:
    worse = spec.worse
    if worse is None:
        return None
    k = len(worse.route)
    if worse.funnel_factor < 1:
        on_route = [s for s in sessions if tuple(s.steps[:k]) == worse.route]
        metric = "goal_rate"
        rate_on = _rate(sum(s.achieved for s in on_route), len(on_route))
        rate_all = _rate(sum(s.achieved for s in sessions), len(sessions))
        expect = "la fila exacta de la ruta en path_summary (ALL, meta primaria) es elegible y efficiency_tier = worse"
    else:
        returned = _returned(sessions)
        on_idx = [i for i, s in enumerate(sessions) if tuple(s.steps) == worse.route]
        on_route = [sessions[i] for i in on_idx]
        metric = "return_30d_rate"
        rate_on = _rate(sum(returned[i] for i in on_idx), len(on_idx))
        rate_all = _rate(sum(returned), len(sessions))
        expect = (
            "la fila exacta de la ruta en path_summary (ALL, primera meta return) es elegible y efficiency_tier = worse"
        )
    return {
        "id": "worse_route",
        "route": list(worse.route),
        "expect": expect,
        "observed": {"sessions": len(on_route), metric: rate_on, f"overall_{metric}": rate_all},
    }


def _framework(spec: JourneySpec, sessions: list[Session]) -> list[dict[str, Any]]:
    fw = spec.framework
    if fw is None:
        return []

    def rate(group: list[Session]) -> dict[str, Any]:
        return {
            "sessions": len(group),
            "next_action_rate": _rate(sum(fw.next_action in s.steps for s in group), len(group)),
        }

    advanced = [s for s in sessions if s.steps[0] in fw.advanced_entries]
    baseline = [s for s in sessions if s.steps[0] == fw.baseline_entry]
    assisted = [s for s in sessions if fw.assistant in s.steps]
    others = [s for s in sessions if fw.assistant not in s.steps]
    return [
        {
            "id": "framework_entry",
            "pages": list(fw.advanced_entries),
            "baseline_page": fw.baseline_entry,
            "next_action": fw.next_action,
            "factor": fw.entry_factor,
            "expect": "en framework_summary (ALL, next_action_by_entry_stage) el IC de la etapa de la primera página "
            "avanzada queda entero sobre el IC de la etapa de baseline_page",
            "observed": {"advanced": rate(advanced), "baseline": rate(baseline)},
        },
        {
            "id": "framework_hybrid",
            "assistant": fw.assistant,
            "next_action": fw.next_action,
            "factor": fw.assistant_factor,
            "expect": "en framework_summary (ALL, next_action_by_assist_mode) el IC de hybrid queda entero sobre el de "
            "content",
            "observed": {"with_assistant": rate(assisted), "without_assistant": rate(others)},
        },
    ]


def planted_effects(spec: JourneySpec, sessions: list[Session], cal: Calendar) -> list[dict[str, Any]]:
    """Efectos de spec 08 §2.1 de este journey, con lo observado (sin censura, toda la historia)."""
    ordered = sorted(sessions, key=lambda s: (s.user, s.start))
    effects = [
        _booster(spec, ordered),
        _bounce(spec.friction, ordered),
        _bounce(spec.explore, ordered),
        _drift(spec, ordered, cal),
        _worse_route(spec, ordered),
    ]
    return [e for e in effects if e is not None] + _framework(spec, ordered) + _calendar_effects(ordered, cal)
