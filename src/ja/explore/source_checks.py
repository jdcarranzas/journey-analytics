"""Chequeos de fuente (spec 03 §2; decisión D2): sobre **todas las filas leídas** (`run.json` → `source.rows_read`).

Lo que el Builder eliminó (llaves nulas, fechas ilegibles o futuras, duplicados) sale de `SourceStats`. El resto
(segmentos y páginas vacías, placeholders, espacios, mayúsculas, `dwell`) se cuenta sobre la fuente cruda, duplicados
incluidos: es lo que entregó la fuente, antes de limpiar.
"""

from __future__ import annotations

from collections import Counter

import polars as pl

from ja.builder.source import SourceStats, read_raw
from ja.config import JourneyConfig
from ja.explore.card import CardRow, of, pct

DAY_SECS = 86_400.0


def case_variant_counts(values: list[str]) -> tuple[int, int]:
    """(filas con una grafía distinta de la canónica, páginas con más de una grafía).

    Canónica = la grafía más frecuente de cada página sin distinguir mayúsculas (desempate alfabético), como el Builder.
    """
    counts = Counter(values)
    canonical: dict[str, str] = {}
    spellings: Counter[str] = Counter()
    for value, _ in sorted(counts.items(), key=lambda item: (-item[1], item[0])):
        canonical.setdefault(value.lower(), value)
        spellings[value.lower()] += 1
    rows = sum(n for value, n in counts.items() if canonical[value.lower()] != value)
    return rows, sum(1 for n in spellings.values() if n > 1)


def raw_counts(raw: pl.DataFrame, config: JourneyConfig) -> dict[str, int]:
    """Conteos sobre la fuente cruda (filas leídas)."""
    node = pl.col(config.columns.node).cast(pl.String)
    stripped = node.str.strip_chars()
    blank = node.is_null() | (stripped == "")
    counts = raw.select(
        blank.sum().alias("blank_state_rows"),
        stripped.is_in(list(config.nodes.unclassified_values)).sum().alias("placeholder_state_rows"),
        (~blank & (node != stripped)).sum().alias("whitespace_state_rows"),
        *[
            (pl.col(c).is_null() | (pl.col(c).cast(pl.String).str.strip_chars() == "")).sum().alias(f"null_{s}_rows")
            for s, c in config.segments.columns.items()
        ],
    ).row(0, named=True)
    out = {k: int(v) for k, v in counts.items()}
    values = raw.select(stripped.alias("v")).filter(pl.col("v").is_not_null() & (pl.col("v") != ""))
    out["case_variant_rows"], out["states_with_case_variants"] = case_variant_counts(values["v"].to_list())
    if config.columns.dwell is not None:
        dwell = pl.col(config.columns.dwell).cast(pl.Float64, strict=False)
        d = raw.select(
            dwell.is_null().sum().alias("null_dwell_rows"),
            (dwell < 0).sum().alias("negative_dwell_rows"),
            (dwell > DAY_SECS).sum().alias("dwell_over_1_day_rows"),
        ).row(0, named=True)
        out.update({k: int(v) for k, v in d.items()})
    return out


def _dropped_rows(stats: SourceStats, total: int) -> list[CardRow]:
    note = "rows read"
    return [
        CardRow("source", "null_user_pct", pct(stats.null_user_rows, total), "pct",
                of(stats.null_user_rows, total, note)),
        CardRow("source", "null_session_pct", pct(stats.null_session_rows, total), "pct",
                of(stats.null_session_rows, total, note)),
        CardRow("source", "null_timestamp_pct", pct(stats.null_timestamp_rows, total), "pct",
                of(stats.null_timestamp_rows, total, note)),
    ]  # fmt: skip


def source_rows(raw: pl.DataFrame, stats: SourceStats, config: JourneyConfig) -> tuple[list[CardRow], dict[str, int]]:
    """Filas de fuente de la data card y los conteos que las respaldan (los usan los tests de verdad plantada)."""
    total = stats.rows_read
    counts = raw_counts(raw, config)
    rows = _dropped_rows(stats, total)
    for segment in config.segments.columns:
        n = counts[f"null_{segment}_rows"]
        rows.append(CardRow("source", f"null_{segment}_pct", pct(n, total), "pct", of(n, total, "rows read")))

    def row(check: str, n: int, section: str = "source") -> CardRow:
        return CardRow(section, check, pct(n, total), "pct", of(n, total, "rows read"))

    rows += [
        row("null_or_blank_state_pct", counts["blank_state_rows"]),
        row("unparseable_timestamp_pct", stats.unparseable_timestamp_rows),
        row("future_timestamp_pct", stats.future_timestamp_rows),
    ]
    if "null_dwell_rows" in counts:
        rows += [
            row("negative_dwell_pct", counts["negative_dwell_rows"], "quality"),
            row("null_dwell_pct", counts["null_dwell_rows"], "quality"),
            row("dwell_over_1_day_pct", counts["dwell_over_1_day_rows"], "quality"),
        ]
    else:
        na = "n/a: no dwell column in columns.dwell"
        rows += [CardRow("quality", c, None, "pct", na) for c in ("negative_dwell_pct", "null_dwell_pct",
                                                                    "dwell_over_1_day_pct")]  # fmt: skip
    case_note = f"{counts['case_variant_rows']} rows with a non-canonical spelling of {total} rows read"
    rows += [
        row("state_with_whitespace_pct", counts["whitespace_state_rows"], "quality"),
        CardRow(
            "quality", "states_with_case_variants", float(counts["states_with_case_variants"]), "states", case_note
        ),
        row("identical_duplicate_rows_pct", stats.duplicate_rows_removed),
    ]
    counts.update(
        rows_read=total, identical_duplicate_rows=stats.duplicate_rows_removed, null_user_rows=stats.null_user_rows,
        null_session_rows=stats.null_session_rows, null_timestamp_rows=stats.null_timestamp_rows,
        unparseable_timestamp_rows=stats.unparseable_timestamp_rows,
        future_timestamp_rows=stats.future_timestamp_rows,
    )  # fmt: skip
    return rows, counts


def read_source_raw(config: JourneyConfig) -> pl.DataFrame:
    return read_raw(config.source.path)
