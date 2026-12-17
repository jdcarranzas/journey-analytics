"""`ja compare-reports` y la parte de reportes del golden (spec 08 §3, D4 de la tanda 06).

Compara el **contenido** de las páginas resumidas (`<run>/reports/<stage>.json`): encabezado, KPIs, oraciones,
tarjetas con sus datos de gráficos, y pie. El HTML y el estilo no entran: cambiar solo el estilo deja todo idéntico.
Cada página se parte en piezas (`header`, `kpis.0`, `see.1`, `blocks.0.cards.1`, `foot`) con un hash por pieza; el
golden guarda esos hashes y el de la página entera.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

GOLDEN_FILE = "golden.json"
MAX_EXAMPLES = 5


def _hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def report_parts(page: dict[str, Any]) -> dict[str, Any]:
    parts: dict[str, Any] = {"header": page["header"]}
    parts |= {f"kpis.{i}": k for i, k in enumerate(page["kpis"])}
    parts |= {f"see.{i}": s for i, s in enumerate(page["see"])}
    for b, block in enumerate(page["blocks"]):
        parts |= {f"blocks.{b}.cards.{c}": {"layout": block["layout"], **card} for c, card in enumerate(block["cards"])}
    return parts | {"foot": page["foot"]}


def page_fingerprint(page: dict[str, Any]) -> dict[str, Any]:
    return {"hash": _hash(page), "parts": {name: _hash(part) for name, part in report_parts(page).items()}}


def run_pages(run_dir: str | Path) -> dict[str, dict[str, Any]]:
    """Las páginas resumidas de una corrida, por etapa (vacío si la corrida no tiene `reports/`)."""
    folder = Path(run_dir) / "reports"
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))}


@dataclass
class ReportSide:
    """Un lado: una corrida (páginas completas) o un golden (solo hashes)."""

    label: str
    pages: dict[str, dict[str, Any]] = field(default_factory=dict[str, dict[str, Any]])
    prints: dict[str, dict[str, Any]] = field(default_factory=dict[str, dict[str, Any]])

    def stages(self) -> set[str]:
        return set(self.pages) | set(self.prints)

    def fingerprint(self, stage: str) -> dict[str, Any]:
        if stage not in self.prints:
            self.prints[stage] = page_fingerprint(self.pages[stage])
        return self.prints[stage]


def load_report_side(path: str | Path) -> ReportSide:
    path = Path(path)
    golden = path / GOLDEN_FILE
    if golden.exists():
        data = json.loads(golden.read_text(encoding="utf-8"))
        return ReportSide(label=f"{path.as_posix()} (golden)", prints=data.get("reports", {}))
    if not (path / "reports").is_dir():
        raise FileNotFoundError(f"{path} no tiene reports/ ni {GOLDEN_FILE}")
    return ReportSide(label=path.as_posix(), pages=run_pages(path))


def _leaves(value: Any, prefix: str) -> dict[str, Any]:
    if isinstance(value, dict):
        return {k: v for key, item in value.items() for k, v in _leaves(item, f"{prefix}.{key}").items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
    if isinstance(value, list):
        return {k: v for i, item in enumerate(value) for k, v in _leaves(item, f"{prefix}.{i}").items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    return {prefix: value}


def _examples(a: dict[str, Any], b: dict[str, Any], parts: list[str]) -> list[str]:
    """Hasta `MAX_EXAMPLES` valores que cambian, con su ruta (solo entre dos corridas)."""
    left, right = report_parts(a), report_parts(b)
    out: list[str] = []
    for part in parts:
        la, lb = _leaves(left.get(part), part), _leaves(right.get(part), part)
        out += [f"    {k}: {la.get(k)!r} -> {lb.get(k)!r}" for k in sorted(set(la) | set(lb)) if la.get(k) != lb.get(k)]
    return out[:MAX_EXAMPLES]


def compare_page(stage: str, a: ReportSide, b: ReportSide) -> list[str]:
    """Líneas `DIFF` de una página; vacío si su contenido es idéntico."""
    if stage not in a.stages() or stage not in b.stages():
        return [f"DIFF report {stage}: solo existe en {'a' if stage in a.stages() else 'b'}"]
    fa, fb = a.fingerprint(stage), b.fingerprint(stage)
    if fa["hash"] == fb["hash"]:
        return []
    pa, pb = fa["parts"], fb["parts"]
    parts = [p for p in [*pa, *(p for p in pb if p not in pa)] if pa.get(p) != pb.get(p)]
    lines = [f"DIFF report {stage}: piezas que difieren: {parts}"]
    if stage in a.pages and stage in b.pages:
        lines += _examples(a.pages[stage], b.pages[stage], parts)
    return lines


def compare_reports(a_path: str | Path, b_path: str | Path) -> tuple[bool, list[str]]:
    a, b = load_report_side(a_path), load_report_side(b_path)
    report = [f"a: {a.label}", f"b: {b.label}", *report_lines(a, b)]
    differ = sum(line.startswith("DIFF") for line in report)
    report.append("RESULT: ALL IDENTICAL" if differ == 0 else f"RESULT: {differ} PAGE(S) DIFFER")
    return differ == 0, report


def report_lines(a: ReportSide, b: ReportSide) -> list[str]:
    lines: list[str] = []
    for stage in sorted(a.stages() | b.stages()):
        diff = compare_page(stage, a, b)
        lines += diff or [f"OK report {stage} ({len(a.fingerprint(stage)['parts'])} piezas)"]
    return lines
