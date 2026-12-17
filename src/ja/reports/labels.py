"""Etiquetas que ve el lector (JA-47a): ningún nombre de columna ni id de chequeo llega crudo a una página.

Un solo mapa para todas las páginas. Los segmentos de la config (`channel`, `device`…) no se conocen de antemano: se
rotulan con su nombre legible ("Channel: Direct"). Los chequeos que nombran un segmento (`null_channel_pct`) usan el
patrón con `{seg}`.
"""

from __future__ import annotations

import re

SEGMENTS = {"visit_type": "Visit", "achieved_primary_goal": "Reached the goal"}
FLAG_VALUES = {"0": "no", "1": "yes"}  # `achieved_primary_goal` y los flags de nodo van 0/1

CHECKS = {
    "anomalous_days": "Days with unusual traffic",
    "avg_daily_sessions": "Sessions per day",
    "complete_weeks": "Complete weeks",
    "daily_sessions_cv": "Day-to-day variation in sessions",
    "distinct_states": "Distinct pages",
    "dwell_over_1_day_pct": "Time on page over 1 day",
    "event_id_in_multiple_sessions_pct": "Hit ids repeated across sessions",
    "future_timestamp_pct": "Timestamps in the future",
    "goal_without_attempt_pct": "Goal reached without an attempt",
    "identical_duplicate_rows_pct": "Duplicate rows",
    "mean_hits_per_session": "Hits per session (mean)",
    "mean_sessions_per_user": "Sessions per user (mean)",
    "median_hits_per_session": "Hits per session (median)",
    "median_sessions_per_user": "Sessions per user (median)",
    "median_weekly_flow_divergence": "Weekly change in navigation (median)",
    "missing_days": "Days without data",
    "navigation_drift_weeks": "Weeks where navigation changed",
    "negative_dwell_pct": "Negative time on page",
    "nodes_kept_by_cap": "Pages kept by the page cap",
    "null_dwell_pct": "Missing time on page",
    "null_or_blank_state_pct": "Missing page names",
    "null_session_pct": "Missing session ids",
    "null_timestamp_pct": "Missing timestamps",
    "null_user_pct": "Missing user ids",
    "other_label_hits_pct": "Hits on pages grouped as Other",
    "p90_hits_per_session": "Hits per session (90th percentile)",
    "p90_sessions_per_user": "Sessions per user (90th percentile)",
    "peak_hour_of_day": "Busiest hour of the day",
    "placeholder_state_hits_pct": "Hits on placeholder page names",
    "rows": "Rows read",
    "rows_kept_in_base_pct": "Rows kept",
    "same_second_same_state_rows_pct": "Repeated hits in the same second",
    "session_goal_rate_pct": "Sessions that reach the goal",
    "sessions": "Sessions",
    "sessions_over_24h_pct": "Sessions longer than 24 hours",
    "sessions_reaching_step_3_pct": "Sessions with 3+ steps",
    "sessions_touching_other_label_pct": "Sessions that touch Other",
    "sessions_with_multiple_users_pct": "Session ids shared by several users",
    "single_session_users_pct": "Users with one session",
    "single_step_sessions_pct": "One-step sessions",
    "state_with_whitespace_pct": "Page names with extra spaces",
    "states_appearing_late_or_ending_early": "Pages that start late or stop early",
    "states_for_80pct_sessions": "Pages that cover 80% of sessions",
    "states_with_case_variants": "Page names with case variants",
    "steps_merged_by_cap_pct": "Steps merged by the page cap",
    "top5_states_hit_share_pct": "Hits on the top 5 pages",
    "unparseable_timestamp_pct": "Unreadable timestamps",
    "unstable_states": "Pages with unstable traffic",
    "user_goal_rate_pct": "Users who reach the goal",
    "users": "Users",
    "users_observable_pct": "Users seen long enough",
    "window_days": "Days in the window",
}
SEGMENT_CHECKS = {
    r"null_(\w+)_pct": "Missing {seg}",
    r"sessions_without_(\w+)_pct": "Sessions without {seg}",
    r"max_weekly_(\w+)_share_swing_pts": "Largest weekly swing in the {seg} mix",
    r"users_with_multiple_(\w+)_values_pct": "Users with more than one {seg}",
}


def _words(name: str) -> str:
    return name.replace("_", " ")


def segment_name(segment: str) -> str:
    return SEGMENTS.get(segment, _words(segment).capitalize())


def group_label(segment: str, value: object) -> str:
    """'Channel: Direct', 'Visit: new', 'Reached the goal: no'."""
    text = str(value)
    if segment in SEGMENTS and segment != "visit_type":
        text = FLAG_VALUES.get(text, text)
    return f"{segment_name(segment)}: {text}"


def check_label(check: str) -> str:
    if check in CHECKS:
        return CHECKS[check]
    for pattern, label in SEGMENT_CHECKS.items():
        match = re.fullmatch(pattern, check)
        if match:
            return label.format(seg=_words(match.group(1)))
    return _words(check).capitalize()
