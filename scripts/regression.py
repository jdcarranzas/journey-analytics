"""Red de regresión: golden master, verificador del Builder y determinismo sobre los 4 journeys sintéticos.

Uso: uv run python scripts/regression.py [--golden] [--determinism] [--update] [--out out/regression]
Sin flags corre golden (+ verificador del Builder) y determinismo.
`--update` reescribe harness/golden/ (solo si el PR lo justifica).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ja.harness.compare import compare, write_golden
from ja.harness.run import run_pipeline
from ja.harness.verifiers import verify_builder

JOURNEYS = ("eventos", "portada", "articulos", "guia")
NOW = "2026-07-31"


def run(journey: str, out: Path) -> Path:
    target = out / journey
    run_pipeline(f"configs/{journey}.json", target, [{"run": {"now": NOW}}])
    return target


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--golden", action="store_true")
    parser.add_argument("--determinism", action="store_true")
    parser.add_argument("--update", action="store_true")
    parser.add_argument("--out", default="out/regression")
    args = parser.parse_args()
    do_all = not (args.golden or args.determinism or args.update)
    out = Path(args.out)
    failures: list[str] = []
    for journey in JOURNEYS:
        first = run(journey, out / "a")
        if args.update:
            print(f"golden actualizado: {write_golden(first, Path('harness/golden') / journey).as_posix()}")
            continue
        checks: list[tuple[str, Path, Path]] = []
        if args.golden or do_all:
            checks.append(("golden", Path("harness/golden") / journey, first))
            ok, report = verify_builder(first)
            print(f"== {journey} · verify builder")
            print("\n".join(report))
            if not ok:
                failures.append(f"{journey}/verify-builder")
        if args.determinism or do_all:
            checks.append(("determinism", first, run(journey, out / "b")))
        for name, a, b in checks:
            identical, report = compare(a, b)
            print(f"== {journey} · {name}")
            print("\n".join(report))
            if not identical:
                failures.append(f"{journey}/{name}")
    if failures:
        print(f"FALLÓ: {', '.join(failures)}")
        return 1
    print("regression: OK")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    sys.exit(main())
