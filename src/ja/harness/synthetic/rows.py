"""De sesiones simuladas a filas de hits (formato de la fuente)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np

from ja.harness.synthetic.simulate import LANGUAGES, RESOLUTIONS, Calendar, Sampler, Session

COLUMNS = (
    "visitor_id", "visit_id", "ts", "page_group", "hit_id", "page_counter", "seconds_on_page", "visit_number",
    "channel", "device_type", "browser_language", "screen_resolution",
)  # fmt: skip
EXTRA_COLUMNS = ("browser_language", "screen_resolution")
_MASK = (1 << 48) - 1


def scramble(n: int, salt: int) -> int:
    """Biyección de enteros de 48 bits: ids únicos que no siguen el orden de creación."""
    return (n * 0x9E3779B97F4A7C15 + salt) & _MASK


def fmt_ts(base: datetime, seconds: int) -> str:
    return f"{base + timedelta(seconds=seconds):%Y-%m-%d %H:%M:%S}"


@dataclass
class Rows:
    """Columnas de la fuente más metadatos por fila (sesión de origen y página limpia)."""

    data: dict[str, list[object]] = field(default_factory=lambda: {c: [] for c in COLUMNS})
    session_idx: list[int] = field(default_factory=list[int])
    clean_page: list[str] = field(default_factory=list[str])
    next_hit: int = 0

    def __len__(self) -> int:
        return len(self.session_idx)

    def append(self, values: dict[str, object], session_idx: int, clean_page: str) -> None:
        for column in COLUMNS:
            self.data[column].append(values[column])
        self.session_idx.append(session_idx)
        self.clean_page.append(clean_page)

    def row(self, i: int) -> dict[str, object]:
        return {c: self.data[c][i] for c in COLUMNS}

    def new_hit_id(self) -> str:
        self.next_hit += 1
        return f"h{scramble(self.next_hit, 0x5EED):012x}"


def _visit_number(rng: np.random.Generator, rank: int) -> int:
    """Contador de visitas de la fuente, a veces repetido o saltado (no se usa para visit_type)."""
    u = rng.random()
    if u < 0.02:
        return max(1, rank - 1)
    if u < 0.03:
        return rank + 2
    return rank


def _reported_dwell(rng: np.random.Generator, gap: int | None) -> float | None:
    """Tiempo en página reportado: casi siempre presente en la última página, a veces en las demás."""
    if gap is None:
        return (
            float(max(1, round(math.exp(math.log(20) + 0.8 * rng.standard_normal()))))
            if rng.random() < 0.85
            else None
        )
    return float(gap) if rng.random() < 0.4 else None


def _channel_for_hit(rng: np.random.Generator, session: Session, hit: int, mode: float) -> str | None:
    if mode < 0.01:
        return None  # sesión sin canal → "unknown"
    if hit == 0:
        return None if mode < 0.03 else session.channel
    if hit == 1 and mode < 0.03:
        return session.channel
    return session.channel if rng.random() < 0.5 else None


def sessions_to_rows(sessions: list[Session], sampler: Sampler, cal: Calendar) -> Rows:
    rng = sampler.rng
    base = datetime(cal.base_date.year, cal.base_date.month, cal.base_date.day)
    rows = Rows()
    user_extra: dict[int, tuple[str, str]] = {}
    for s_idx, session in enumerate(sessions):
        if session.user not in user_extra:
            user_extra[session.user] = (
                sampler.pick(LANGUAGES, ("lang",)),
                sampler.pick(RESOLUTIONS, ("res",)),
            )
        lang, res = user_extra[session.user]
        visitor = f"u{scramble(session.user, 0xA11CE):012x}"
        visit = f"v{scramble(s_idx, 0xB0B):012x}"
        visit_number = _visit_number(rng, session.rank)
        mode = rng.random()
        n = len(session.hit_pages)
        for h, (page, offset) in enumerate(zip(session.hit_pages, session.hit_offsets, strict=True)):
            gap = session.hit_offsets[h + 1] - offset if h < n - 1 else None
            values: dict[str, object] = {
                "visitor_id": visitor,
                "visit_id": visit,
                "ts": fmt_ts(base, session.start + offset),
                "page_group": page,
                "hit_id": rows.new_hit_id(),
                "page_counter": h + 1,
                "seconds_on_page": _reported_dwell(rng, gap),
                "visit_number": visit_number,
                "channel": _channel_for_hit(rng, session, h, mode),
                "device_type": session.device,
                "browser_language": lang,
                "screen_resolution": res,
            }
            rows.append(values, s_idx, page)
    return rows
