"""Umbrales `warn` / `fail` de la data card (spec 03 §2; decisión D3 de la tanda 02).

Único lugar donde viven. `tests/explore/test_card.py` los compara con la tabla de la spec para que no se separen.
Los porcentajes están en puntos porcentuales (0.1 = 0.1 %). `<segmento>` vale para cada segmento de la config.
Un chequeo que no está aquí es `info` (sin umbral).
"""

from __future__ import annotations

THRESHOLDS: dict[str, tuple[float, float]] = {
    "null_user_pct": (0.1, 1.0),
    "null_session_pct": (0.1, 1.0),
    "null_timestamp_pct": (0.1, 1.0),
    "sessions_without_<segmento>_pct": (1.0, 5.0),
    "null_or_blank_state_pct": (1.0, 5.0),
    "unparseable_timestamp_pct": (0.01, 0.5),
    "future_timestamp_pct": (0.0001, 0.01),
    "negative_dwell_pct": (0.01, 0.5),
    "identical_duplicate_rows_pct": (0.1, 1.0),
    "same_second_same_state_rows_pct": (1.0, 5.0),
    "event_id_in_multiple_sessions_pct": (0.01, 0.5),
    "sessions_with_multiple_users_pct": (0.1, 1.0),
    "sessions_over_24h_pct": (0.1, 1.0),
    "placeholder_state_hits_pct": (0.5, 2.0),
    "missing_days": (1.0, 3.0),
    "anomalous_days": (3.0, 10.0),
    "states_appearing_late_or_ending_early": (1.0, 3.0),
    "unstable_states": (1.0, 4.0),
    "navigation_drift_weeks": (1.0, 3.0),
}


def threshold_for(check: str, segments: tuple[str, ...] = ()) -> tuple[float, float] | None:
    """Umbrales de un chequeo; los `sessions_without_<segmento>_pct` usan la plantilla.

    `null_<segmento>_pct` (por hit) es `info` desde JA-16b (ADR 0001): lo que afecta los resultados es la sesión sin
    ningún valor, no el hit sin valor.
    """
    if check in THRESHOLDS:
        return THRESHOLDS[check]
    if any(check == f"sessions_without_{s}_pct" for s in segments):
        return THRESHOLDS["sessions_without_<segmento>_pct"]
    return None


def status_for(value: float | None, limits: tuple[float, float] | None) -> str:
    """`fail` si value ≥ fail_at; `warn` si value ≥ warn_at; si no `ok`. Sin umbral o sin valor: `info`."""
    if limits is None or value is None:
        return "info"
    warn_at, fail_at = limits
    if value >= fail_at:
        return "fail"
    if value >= warn_at:
        return "warn"
    return "ok"
