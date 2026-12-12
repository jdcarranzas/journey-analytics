"""A dónde va la gente después (`edges` y columnas de `step_metrics`, spec 04 §5), sobre `runs`.

Un movimiento es un par de pasos seguidos de una sesión (`src` → `dst`); la salida no es un movimiento. `prob` = de los
movimientos que salen de `src`, fracción que va a `dst` (suma 1 por `src`).
"""

from __future__ import annotations

import polars as pl

from ja.stats import entropy_bits

SESSION_KEY = ["user_id", "session_id"]
EDGE_COLUMNS = ["src", "dst", "transitions", "sessions", "prob"]
NEXT_COLUMNS = ["state", "next_step_entropy", "next_step_choices", "top_next_state", "top_next_share"]
DECIMALS = 10  # log2: redondeo para que el golden sea igual en Windows y Linux


def edges(runs: pl.DataFrame) -> pl.DataFrame:
    nxt = pl.col("state").shift(-1).over(SESSION_KEY, order_by="run_idx")
    moves = runs.select(*SESSION_KEY, pl.col("state").alias("src"), nxt.alias("dst")).drop_nulls("dst")
    return (
        moves.group_by("src", "dst")
        .agg(
            pl.len().cast(pl.Int64).alias("transitions"),
            pl.struct(SESSION_KEY).n_unique().cast(pl.Int64).alias("sessions"),
        )
        .with_columns((pl.col("transitions") / pl.col("transitions").sum().over("src")).alias("prob"))
        .sort("src", "dst")
        .select(EDGE_COLUMNS)
    )


def next_steps(edge_table: pl.DataFrame) -> pl.DataFrame:
    """Por origen: entropía del paso siguiente (bits), 2^entropía y el destino más común (desempate por nombre)."""
    rows: list[dict[str, object]] = []
    for (src,), part in edge_table.sort("src", "dst").group_by("src", maintain_order=True):
        top = part.sort(["transitions", "dst"], descending=[True, False]).row(0, named=True)
        h = round(entropy_bits(part["transitions"].to_list()), DECIMALS)
        rows.append(
            {"state": src, "next_step_entropy": h, "next_step_choices": round(2**h, DECIMALS),
             "top_next_state": top["dst"], "top_next_share": top["prob"]}
        )  # fmt: skip
    schema = {"state": pl.String, "next_step_entropy": pl.Float64, "next_step_choices": pl.Float64,
              "top_next_state": pl.String, "top_next_share": pl.Float64}  # fmt: skip
    return pl.DataFrame(rows, schema=schema, orient="row")
