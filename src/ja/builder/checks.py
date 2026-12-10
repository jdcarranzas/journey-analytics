"""Chequeos internos del Builder (spec 01 §7): si alguno falla, la corrida falla."""

from __future__ import annotations

from datetime import timedelta

import polars as pl

from ja.builder.visits import RETURN_DAYS, VisitContext

SESSION_KEY = ["user_id", "session_id"]
SOURCE_COLUMNS = [
    "user_id",
    "session_id",
    "hit_id",
    "state_raw",
    "ts",
    "dwell_reported",
    "visit_num",
    "order_tiebreak",
]


class BuilderCheckError(RuntimeError):
    """Uno o más chequeos internos no se cumplen."""

    def __init__(self, failures: list[str]) -> None:
        self.failures = failures
        super().__init__("Chequeos internos del Builder fallaron:\n" + "\n".join(f"  - {f}" for f in failures))


def _no_duplicate_hits(events: pl.DataFrame, segments: list[str]) -> str | None:
    n = events.select([*SOURCE_COLUMNS, *segments]).is_duplicated().sum()
    return f"1. hay {n} hits duplicados después de deduplicar" if n else None


def _hits_match_runs(runs: pl.DataFrame, sessions: pl.DataFrame) -> str | None:
    per_session = runs.group_by(SESSION_KEY).agg(pl.col("hits_in_run").sum().alias("h"), pl.len().alias("r"))
    joined = sessions.select(*SESSION_KEY, "n_hits", "n_steps").join(per_session, on=SESSION_KEY, how="full")
    bad_hits = joined.filter(pl.col("h") != pl.col("n_hits")).height + joined["h"].null_count()
    return f"2. {bad_hits} sesiones con sum(hits_in_run) distinto de n_hits" if bad_hits else None


def _steps_match_runs(runs: pl.DataFrame, sessions: pl.DataFrame) -> str | None:
    per_session = runs.group_by(SESSION_KEY).agg(pl.len().cast(pl.Int64).alias("r"))
    joined = sessions.select(*SESSION_KEY, "n_steps").join(per_session, on=SESSION_KEY, how="full")
    bad = joined.filter(pl.col("r") != pl.col("n_steps")).height + joined["r"].null_count()
    return f"3. {bad} sesiones con n_steps distinto de las filas de runs" if bad else None


def _unique_sessions(sessions: pl.DataFrame) -> str | None:
    n = sessions.select(SESSION_KEY).is_duplicated().sum()
    return f"4. {n} filas de sessions repetidas" if n else None


def _one_new_per_user(sessions: pl.DataFrame) -> str | None:
    """Cada usuario tiene exactamente una primera sesión (`new` o `unknown`) y a lo más una `new`."""
    first = sessions.group_by("user_id").agg(
        (pl.col("visit_type") == "new").sum().alias("new"),
        pl.col("visit_type").is_in(["new", "unknown"]).sum().alias("first"),
        (pl.col("session_rank") == 1).sum().alias("rank1"),
    )
    bad = first.filter((pl.col("new") > 1) | (pl.col("first") != pl.col("rank1")) | (pl.col("first") > 1)).height
    return f"5. {bad} usuarios con visit_type new/unknown inconsistente" if bad else None


def _censoring(sessions: pl.DataFrame, context: VisitContext) -> str | None:
    bad = 0
    for days in RETURN_DAYS:
        censored = pl.col("session_end") > context.data_end - timedelta(days=days)
        mismatch = censored != pl.col(f"returned_{days}d").is_null()
        bad += sessions.filter(mismatch).height
    return f"6. {bad} valores de retorno nulos sin censura (o censurados sin nulo)" if bad else None


def run_builder_checks(
    events: pl.DataFrame,
    runs: pl.DataFrame,
    sessions: pl.DataFrame,
    visits: pl.DataFrame,
    context: VisitContext,
    segments: list[str],
) -> None:
    """Corre los 6 chequeos. `visits` = todas las visitas (tipo de visita y censura usan toda la historia)."""
    failures = [
        _no_duplicate_hits(events, segments),
        _hits_match_runs(runs, sessions),
        _steps_match_runs(runs, sessions),
        _unique_sessions(sessions),
        _one_new_per_user(visits),
        _censoring(visits, context),
    ]
    problems = [f for f in failures if f is not None]
    if problems:
        raise BuilderCheckError(problems)
