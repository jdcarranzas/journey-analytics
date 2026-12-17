"""`ja compare` y golden master: comparación tabla por tabla, por esquema y contenido ordenado por llave."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import polars as pl

from ja.harness.reports import GOLDEN_FILE, ReportSide, load_report_side, page_fingerprint, report_lines, run_pages

GOLDEN_SCHEMA = "ja-golden/1"
MAX_EXAMPLES = 5
TABLE_KEYS: dict[str, list[str]] = {
    "events": ["user_id", "session_id", "hit_idx"],
    "runs": ["user_id", "session_id", "run_idx"],
    "sessions": ["user_id", "session_id"],
    "node_ranking": ["node"],
    "events_scored": ["user_id", "session_id", "step_position"],
    "session_scores": ["user_id", "session_id"],
}


@dataclass
class TableFingerprint:
    rows: int
    columns: list[tuple[str, str]]
    column_hashes: dict[str, str]

    @property
    def table_hash(self) -> str:
        payload = json.dumps([self.columns, sorted(self.column_hashes.items())])
        return hashlib.sha256(payload.encode()).hexdigest()


@dataclass
class Side:
    """Un lado de la comparación: una corrida (tablas completas) o un golden (solo huellas)."""

    label: str
    frames: dict[str, pl.DataFrame] = field(default_factory=dict[str, pl.DataFrame])
    fingerprints: dict[str, TableFingerprint] = field(default_factory=dict[str, TableFingerprint])

    def names(self) -> set[str]:
        return set(self.frames) | set(self.fingerprints)

    def fingerprint(self, name: str) -> TableFingerprint:
        if name not in self.fingerprints:
            self.fingerprints[name] = fingerprint(name, self.frames[name])
        return self.fingerprints[name]


def sort_keys(name: str, frame: pl.DataFrame) -> list[str]:
    keys = TABLE_KEYS.get(name)
    if keys and all(k in frame.columns for k in keys):
        return keys
    return [c for c, dtype in frame.schema.items() if not isinstance(dtype, pl.List | pl.Struct | pl.Array)]


def canonical(name: str, frame: pl.DataFrame) -> pl.DataFrame:
    return frame.sort(sort_keys(name, frame), nulls_last=True)


def _column_hash(series: pl.Series) -> str:
    payload = json.dumps(series.to_list(), default=str, ensure_ascii=False, allow_nan=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def fingerprint(name: str, frame: pl.DataFrame) -> TableFingerprint:
    ordered = canonical(name, frame)
    return TableFingerprint(
        rows=frame.height,
        columns=[(c, str(t)) for c, t in frame.schema.items()],
        column_hashes={c: _column_hash(ordered.get_column(c)) for c in frame.columns},
    )


def load_side(path: str | Path) -> Side:
    path = Path(path)
    golden = path / GOLDEN_FILE
    if golden.exists():
        data = json.loads(golden.read_text(encoding="utf-8"))
        prints = {
            name: TableFingerprint(t["rows"], [tuple(c) for c in t["columns"]], t["column_hashes"])
            for name, t in data["tables"].items()
        }
        return Side(label=f"{path.as_posix()} (golden)", fingerprints=prints)
    tables_dir = path / "tables"
    if not tables_dir.is_dir():
        raise FileNotFoundError(f"{path} no tiene tables/ ni {GOLDEN_FILE}")
    frames = {p.stem: pl.read_parquet(p) for p in sorted(tables_dir.glob("*.parquet"))}
    return Side(label=path.as_posix(), frames=frames)


def write_golden(run_dir: str | Path, golden_dir: str | Path) -> Path:
    """Guarda un hash por columna y por tabla (esquema + contenido ordenado), el resumen de filas y el hash del JSON de
    cada página resumida, por pieza (D4 de la tanda 06)."""
    side = load_side(run_dir)
    run_info = json.loads((Path(run_dir) / "run.json").read_text(encoding="utf-8"))
    tables: dict[str, Any] = {}
    for name in sorted(side.frames):
        fp = side.fingerprint(name)
        tables[name] = {
            "rows": fp.rows,
            "table_hash": fp.table_hash,
            "columns": fp.columns,
            "column_hashes": fp.column_hashes,
        }
    out = Path(golden_dir)
    out.mkdir(parents=True, exist_ok=True)
    reports = {stage: page_fingerprint(page) for stage, page in run_pages(run_dir).items()}
    payload = {
        "schema": GOLDEN_SCHEMA,
        "journey_id": run_info["journey_id"],
        "now": run_info["now"],
        "tables": tables,
        "reports": reports,
    }
    target = out / GOLDEN_FILE
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return target


def _row_examples(name: str, a: pl.DataFrame, b: pl.DataFrame, columns: list[str], atol: float) -> list[str]:
    keys = sort_keys(name, a)
    left, right = canonical(name, a), canonical(name, b)
    if left.height != right.height:
        only_a = left.join(right, on=keys, how="anti").head(MAX_EXAMPLES)
        only_b = right.join(left, on=keys, how="anti").head(MAX_EXAMPLES)
        return [f"    solo en a: {r}" for r in only_a.select(keys).rows()] + [
            f"    solo en b: {r}" for r in only_b.select(keys).rows()
        ]
    mask = pl.Series([False] * left.height)
    for column in columns:
        mask = mask | _differs(left.get_column(column), right.get_column(column), atol)
    rows = pl.Series(range(left.height)).filter(mask).head(MAX_EXAMPLES).to_list()
    out: list[str] = []
    for i in rows:
        key = tuple(left.row(i, named=True)[k] for k in keys)
        changes = {c: (left[c][i], right[c][i]) for c in columns if left[c][i] != right[c][i]}
        out.append(f"    {key}: {changes}")
    return out


def _differs(a: pl.Series, b: pl.Series, atol: float) -> pl.Series:
    if atol > 0 and a.dtype.is_float() and b.dtype.is_float():
        both_null = a.is_null() & b.is_null()
        return ~(both_null | ((a - b).abs() <= atol).fill_null(False))
    if isinstance(a.dtype, pl.List) or a.dtype != b.dtype:
        return pl.Series([x != y for x, y in zip(a.to_list(), b.to_list(), strict=True)])
    return a.ne_missing(b).fill_null(True)


def _compare_table(name: str, a: Side, b: Side, atol: float) -> list[str]:
    if name not in a.names() or name not in b.names():
        return [f"DIFF {name}: solo existe en {'a' if name in a.names() else 'b'}"]
    fa, fb = a.fingerprint(name), b.fingerprint(name)
    if fa.table_hash == fb.table_hash:
        return []
    lines = [f"DIFF {name}: filas a={fa.rows} b={fb.rows}"]
    if fa.columns != fb.columns:
        lines.append(f"  esquema distinto:\n    a: {fa.columns}\n    b: {fb.columns}")
    differing = [c for c, h in fa.column_hashes.items() if fb.column_hashes.get(c, h) != h]
    if differing:
        lines.append(f"  columnas que difieren: {differing}")
    if name in a.frames and name in b.frames:
        examples = _row_examples(name, a.frames[name], b.frames[name], differing, atol)
        if atol > 0 and fa.columns == fb.columns and fa.rows == fb.rows and not examples:
            return []  # las diferencias quedan dentro de la tolerancia
        lines += examples
    return lines


def _report_side(path: str | Path) -> ReportSide:
    try:
        return load_report_side(path)
    except FileNotFoundError:
        return ReportSide(label=Path(path).as_posix())  # una corrida sin reports/: sin páginas


def compare(
    a_path: str | Path, b_path: str | Path, atol: float = 0.0, skip_reports: bool = False
) -> tuple[bool, list[str]]:
    """Devuelve (idénticas, líneas del informe): tablas y, salvo `skip_reports`, el contenido de las páginas resumidas.

    Con `atol` > 0 las columnas float se comparan con tolerancia (las páginas, no: su JSON va exacto).
    """
    a, b = load_side(a_path), load_side(b_path)
    report = [f"a: {a.label}", f"b: {b.label}"]
    differing = 0
    for name in sorted(a.names() | b.names()):
        lines = _compare_table(name, a, b, atol)
        if lines:
            differing += 1
            report += lines
        else:
            report.append(f"OK {name} ({a.fingerprint(name).rows} filas)")
    pages = [] if skip_reports else report_lines(_report_side(a_path), _report_side(b_path))
    report += pages
    pages_differ = sum(line.startswith("DIFF") for line in pages)
    counts = [f"{differing} TABLE(S)"] * bool(differing) + [f"{pages_differ} PAGE(S)"] * bool(pages_differ)
    report.append(f"RESULT: {' AND '.join(counts)} DIFFER" if counts else "RESULT: ALL IDENTICAL")
    return not counts, report
