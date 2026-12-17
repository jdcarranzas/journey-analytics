"""Simulación de usuarios, sesiones y hits limpios (sin problemas de calidad) para un journey sintético."""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import accumulate

import numpy as np

from ja.harness.synthetic.specs import EXIT, BounceEffect, JourneySpec

DAY = 86_400
MAX_STEPS = 40
MAX_SESSIONS_PER_USER = 8
CHANNELS = {
    "Organic": 30.0, "Direct": 22.0, "Paid Search": 14.0, "Social": 10.0, "Email": 8.0, "Referral": 7.0,
    "Display": 5.0, "Affiliate": 4.0,
}  # fmt: skip
DEVICES = {"Mobile": 55.0, "Desktop": 38.0, "Tablet": 7.0}
LANGUAGES = {"es": 70.0, "en": 20.0, "pt": 10.0}
RESOLUTIONS = {"1920x1080": 40.0, "1366x768": 25.0, "390x844": 25.0, "768x1024": 10.0}
HOUR_WEIGHTS = [1, 1, 1, 1, 1, 2, 3, 5, 7, 8, 8, 8, 9, 9, 8, 8, 8, 9, 10, 11, 11, 9, 6, 3]


@dataclass(frozen=True)
class Calendar:
    """Fechas de la simulación, como días desde `base_date`."""

    base_date: date
    n_days: int
    missing_day: int
    spike_day: int


@dataclass
class Session:
    user: int
    rank: int
    start: int  # segundos desde base_date 00:00:00
    steps: list[str]
    hit_pages: list[str] = field(default_factory=list[str])
    hit_offsets: list[int] = field(default_factory=list[int])
    channel: str | None = None
    device: str = ""
    achieved: bool = False
    bounces: dict[str, int] = field(default_factory=dict[str, int])
    arrivals: dict[str, int] = field(default_factory=dict[str, int])

    @property
    def end(self) -> int:
        return self.start + self.hit_offsets[-1]


class Sampler:
    """Muestreo por pesos con caché de acumulados (rápido y determinista)."""

    def __init__(self, rng: np.random.Generator) -> None:
        self.rng = rng
        self._cache: dict[tuple[object, ...], tuple[list[str], list[float]]] = {}

    def pick(self, weights: dict[str, float], key: tuple[object, ...] | None = None) -> str:
        if key is not None and key in self._cache:
            names, cum = self._cache[key]
        else:
            names = list(weights)
            cum = list(accumulate(weights[n] for n in names))
            if key is not None:
                self._cache[key] = (names, cum)
        u = self.rng.random() * cum[-1]
        return names[min(bisect.bisect_right(cum, u), len(names) - 1)]


def _adjusted(spec: JourneySpec, page: str, drift_on: bool, frustrated: bool, low: bool) -> dict[str, float]:
    weights = dict(spec.transitions[page])
    if drift_on and spec.drift is not None and page == spec.drift.src:
        weights[spec.drift.dst] = weights.get(spec.drift.dst, 0.0) + spec.drift.weight
    funnel_factor = 1.0
    if frustrated and spec.friction is not None:
        weights[EXIT] = weights.get(EXIT, 0.0) * spec.friction.exit_factor
        funnel_factor *= 0.3
    if low and spec.worse is not None:
        funnel_factor *= spec.worse.funnel_factor
    if funnel_factor != 1.0:
        for name in spec.funnel_pages:
            if name in weights:
                weights[name] *= funnel_factor
    return weights


def _framework_factor(spec: JourneySpec, advanced: bool, assisted: bool) -> float:
    fw = spec.framework
    if fw is None:
        return 1.0
    return (fw.entry_factor if advanced else 1.0) * (fw.assistant_factor if assisted else 1.0)


def _bounce_for(spec: JourneySpec, page: str) -> BounceEffect | None:
    for effect in (spec.friction, spec.explore):
        if effect is not None and effect.page == page:
            return effect
    return None


def simulate_path(spec: JourneySpec, sampler: Sampler, day: int) -> Session:
    """Camino de una sesión (pasos sin repeticiones) con los efectos de fricción, deriva y ruta peor."""
    rng = sampler.rng
    session = Session(user=-1, rank=0, start=0, steps=[])
    if spec.start_page is not None:
        if rng.random() < spec.p_skip_start:
            session.steps.append(sampler.pick(spec.pre_start, ("pre",)))
            return session
        if rng.random() < spec.p_pre_start:
            session.steps.append(sampler.pick(spec.pre_start, ("pre",)))
        current = spec.start_page
    else:
        current = sampler.pick(spec.entries, ("entry",))
    drift_on = spec.drift is not None and spec.drift.week_offset <= day < spec.drift.week_offset + 7
    low = spec.worse is not None and spec.worse.funnel_factor < 1 and current == spec.worse.route[0]
    frustrated = False
    fw = spec.framework
    advanced, assisted = fw is not None and current in fw.advanced_entries, False
    while len(session.steps) < MAX_STEPS:
        prev = session.steps[-1] if session.steps else None
        session.steps.append(current)
        bounce = _bounce_for(spec, current)
        if bounce is not None and prev is not None and prev != current and prev not in spec.pre_start:
            session.arrivals[current] = session.arrivals.get(current, 0) + 1
            if rng.random() < bounce.p_back:
                session.bounces[current] = session.bounces.get(current, 0) + 1
                frustrated = frustrated or bounce.costly
                current = prev
                continue
        weights = _adjusted(spec, current, drift_on, frustrated, low)
        key: tuple[object, ...] = (current, drift_on, frustrated, low)
        if fw is not None:  # sin marco, ni un número al azar de más: los otros parquet no cambian
            assisted = assisted or current == fw.assistant
            factor = _framework_factor(spec, advanced, assisted)
            if factor != 1.0 and fw.next_action in weights:
                weights[fw.next_action] *= factor
                key = (*key, factor)
        nxt = sampler.pick(weights, key)
        if nxt == EXIT:
            break
        current = nxt
    session.achieved = any(step in spec.goal_pages for step in session.steps)
    return session


def _dwell(rng: np.random.Generator, median: float) -> int:
    return max(1, round(math.exp(math.log(median) + 0.8 * rng.standard_normal())))


def lay_out_hits(spec: JourneySpec, session: Session, rng: np.random.Generator) -> None:
    """Convierte pasos en hits: recargas (2 hits en el mismo nodo), empates en el mismo segundo y tiempos."""
    pages: list[str] = []
    offsets: list[int] = []
    t = 0
    for i, page in enumerate(session.steps):
        n_hits = 2 if rng.random() < 0.08 else 1
        median = 45.0 if page in spec.slow_pages else 22.0
        for h in range(n_hits):
            pages.append(page)
            offsets.append(t)
            last_hit = i == len(session.steps) - 1 and h == n_hits - 1
            if last_hit:
                break
            reload_next = h < n_hits - 1
            tie = rng.random() < (0.35 if reload_next else 0.01)
            t += 0 if tie else _dwell(rng, 4.0 if reload_next else median)
    session.hit_pages = pages
    session.hit_offsets = offsets


def _first_day(rng: np.random.Generator, cal: Calendar) -> int:
    while True:
        day = int(rng.integers(0, cal.n_days))
        weekend = (cal.base_date + timedelta(days=day)).weekday() >= 5
        weight = 0.7 if weekend else 1.0
        if rng.random() < weight:
            return day


def _start_second(rng: np.random.Generator, day: int, sampler: Sampler) -> int:
    hour = int(sampler.pick({str(h): float(w) for h, w in enumerate(HOUR_WEIGHTS)}, ("hour",)))
    return day * DAY + hour * 3600 + int(rng.integers(0, 3600))


def _touches_missing_day(session: Session, cal: Calendar) -> bool:
    """El día faltante es pérdida de datos: una visita que lo toca no se registra (no se corre a otro día)."""
    lo, hi = cal.missing_day * DAY, (cal.missing_day + 1) * DAY
    return session.start < hi and session.end >= lo


def _return_probability(spec: JourneySpec, session: Session) -> float:
    p = 0.32 + (0.15 if session.achieved else 0.0)
    worse = spec.worse
    if worse is not None and worse.return_factor < 1 and tuple(session.steps) == worse.route:
        p *= worse.return_factor
    return p


def simulate_user(spec: JourneySpec, sampler: Sampler, cal: Calendar, user: int, first_day: int) -> list[Session]:
    rng = sampler.rng
    device = sampler.pick(DEVICES, ("device",))
    sessions: list[Session] = []
    start = _start_second(rng, first_day, sampler)
    while start < cal.n_days * DAY and len(sessions) < MAX_SESSIONS_PER_USER:
        session = simulate_path(spec, sampler, start // DAY)
        session.user, session.rank, session.start = user, len(sessions) + 1, start
        session.channel = sampler.pick(CHANNELS, ("channel",))
        session.device = device if rng.random() >= 0.03 else sampler.pick(DEVICES, ("device",))
        lay_out_hits(spec, session, rng)
        if session.end >= cal.n_days * DAY:
            break
        if not _touches_missing_day(session, cal):
            sessions.append(session)
        if rng.random() >= _return_probability(spec, session):
            break
        mean_gap_days = 5.0 if rng.random() < 0.75 else 30.0
        start = session.end + 600 + int(rng.exponential(mean_gap_days) * DAY)
    return sessions


def simulate_journey(spec: JourneySpec, sampler: Sampler, cal: Calendar) -> list[Session]:
    """Todas las sesiones limpias del journey, con usuarios extra el día de pico."""
    first_days = [_first_day(sampler.rng, cal) for _ in range(spec.n_users)]
    n_spike = round(2 * spec.n_users / cal.n_days)
    first_days += [cal.spike_day] * n_spike
    sessions: list[Session] = []
    for user, day in enumerate(first_days):
        sessions.extend(simulate_user(spec, sampler, cal, user, day))
    return sessions
