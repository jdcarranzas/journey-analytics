"""Columnas de etapa por sesión (spec 06 §2 y §4, D3 de la tanda 07).

Se calculan sobre `runs` (los pasos desde el inicio). Una página del marco es un nodo de `stages` (la escalera) o de
`lateral`; la acción siguiente y el asistente no son páginas del marco, pero una visita que los toca sí está en el
marco.

- Lectura significativa: un paso en una página del marco con `dwell_run` ≥ `min_read_secs`. `dwell_run` ya usa el
  `dwell` reportado como respaldo en el último hit (D04); sin tiempo no hay lectura.
- `entry_group`: grupo (etapa o grupo lateral) de la primera página del marco.
- `entry_stage`: etapa de la primera página de la escalera (si la visita entra por lateral, la primera etapa que toca
  después; nula si ninguna).
- `max_stage`: la etapa más alta con lectura significativa. `stage_gain` = posición de `max_stage` − posición de
  `entry_stage`; nulo si falta alguna.
- `stage_moves_back`: en la secuencia de pasos de la escalera (sin los laterales ni las demás páginas), las veces que
  la etapa baja.
- `read_pages`: páginas del marco distintas con lectura.
- `consumer_state`: `next_action_state` si llegó a la acción siguiente; si no, el estado de `states` que contiene
  `max_stage` (el primero en el orden de la config); si no, `start_state`.
- `assist_mode`: `content` (lectura sin asistente), `assistant` (asistente sin lectura), `hybrid` (los dos), `none`.
- `journey_type`: ver `ja.framework.types`.

Las visitas que no tocan ningún nodo del marco quedan con todas estas columnas nulas.
"""

from __future__ import annotations

import polars as pl

from ja.config.models import FrameworkConfig
from ja.framework.types import journey_type

KEY = ["journey_id", "user_id", "session_id"]
COLUMNS = [
    "entry_group",
    "entry_stage",
    "max_stage",
    "stage_gain",
    "stage_moves_back",
    "read_pages",
    "reached_next_action",
    "next_action_step",
    "consumer_state",
    "assist_mode",
    "journey_type",
]


def _state_of(fw: FrameworkConfig) -> dict[str, str]:
    """Etapa → estado del consumidor (el primero de `states` que la contiene)."""
    out: dict[str, str] = {}
    for state, stages in fw.states.items():
        for stage in stages:
            out.setdefault(stage, state)
    return out


def _marked_runs(runs: pl.DataFrame, fw: FrameworkConfig) -> pl.LazyFrame:
    stage_idx = {node: i for i, nodes in enumerate(fw.stages.values()) for node in nodes}
    group = {node: name for name, nodes in (*fw.stages.items(), *fw.lateral.items()) for node in nodes}
    state = pl.col("state")
    return (
        runs.lazy()
        .select(*KEY, "run_idx", "state", "dwell_run")
        .with_columns(
            stage_idx=state.replace_strict(stage_idx, default=None, return_dtype=pl.Int32),
            group=state.replace_strict(group, default=None, return_dtype=pl.String),
            is_next=state.is_in(fw.next_action_nodes),
            is_assist=state.is_in(fw.assistant_nodes),
        )
        .with_columns(
            is_read=pl.col("group").is_not_null() & (pl.col("dwell_run") >= fw.min_read_secs).fill_null(False)
        )
        .with_columns(in_fw=pl.col("group").is_not_null() | pl.col("is_next") | pl.col("is_assist"))
        .sort([*KEY, "run_idx"])
    )


def stage_columns(runs: pl.DataFrame, fw: FrameworkConfig) -> pl.DataFrame:
    """Una fila por sesión que toca el marco, con `KEY` + `COLUMNS`."""
    ladder = list(fw.stages)
    idx = pl.col("stage_idx")
    per_session = (
        _marked_runs(runs, fw)
        .group_by(KEY)
        .agg(
            in_fw=pl.col("in_fw").any(),
            entry_group=pl.col("group").drop_nulls().first(),
            entry_idx=idx.drop_nulls().first(),
            max_idx=idx.filter(pl.col("is_read")).max(),
            stage_moves_back=(idx.drop_nulls().diff() < 0).sum().cast(pl.Int64),
            read_pages=pl.col("state").filter(pl.col("is_read")).n_unique().cast(pl.Int64),
            reached=pl.col("is_next").any(),
            next_action_step=pl.col("run_idx").filter(pl.col("is_next")).min(),
            assisted=pl.col("is_assist").any(),
        )
        .filter(pl.col("in_fw"))
    )
    names = dict(enumerate(ladder))
    by_state = _state_of(fw)
    read = pl.col("read_pages") > 0
    return (
        per_session.with_columns(
            entry_stage=pl.col("entry_idx").replace_strict(names, default=None, return_dtype=pl.String),
            max_stage=pl.col("max_idx").replace_strict(names, default=None, return_dtype=pl.String),
            stage_gain=(pl.col("max_idx") - pl.col("entry_idx")).cast(pl.Int64),
            reached_next_action=pl.col("reached").cast(pl.Int8),
        )
        .with_columns(
            consumer_state=pl.when(pl.col("reached"))
            .then(pl.lit(fw.next_action_state))
            .otherwise(pl.col("max_stage").replace_strict(by_state, default=fw.start_state, return_dtype=pl.String)),
            assist_mode=pl.when(read & pl.col("assisted"))
            .then(pl.lit("hybrid"))
            .when(read)
            .then(pl.lit("content"))
            .when(pl.col("assisted"))
            .then(pl.lit("assistant"))
            .otherwise(pl.lit("none")),
        )
        .with_columns(journey_type(fw))
        .select(*KEY, *COLUMNS)
        .sort(KEY)
        .collect()
    )


def add_stage_columns(sessions: pl.DataFrame, runs: pl.DataFrame, fw: FrameworkConfig) -> pl.DataFrame:
    """`sessions` con las columnas del marco al final (nulas fuera del marco); mismo orden de filas."""
    return sessions.join(stage_columns(runs, fw), on=KEY, how="left", maintain_order="left")
