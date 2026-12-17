"""Red de regresión: golden master, verificadores y determinismo sobre los 4 journeys sintéticos.

Uso: uv run python scripts/regression.py [--golden] [--determinism] [--update] [--out out/regression]
Sin flags corre golden (+ verificadores independientes + verdad plantada) y determinismo, cada uno sobre las tablas y
sobre el contenido de las páginas resumidas (`compare-reports`), más `rebuild-check` de los reportes. Con golden corre
además `check-window` en los 4 journeys y, en `SEQ_JOURNEY`, la secuencia `harness/seq.json` + `check-history` (D10 de
la tanda 07).
`--update` reescribe harness/golden/ (solo si el PR lo justifica).

Con golden escribe `metrics.extra.json` (estándar §9): verdad plantada recuperada y tiempos por etapa (suma de los 4
journeys). Se escribe también si algo falla.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

from ja.harness.compare import compare, write_golden
from ja.harness.history_checks import check_history, check_window
from ja.harness.reports import compare_reports
from ja.harness.run import run_pipeline
from ja.harness.verifiers import verify_builder
from ja.harness.verifiers.framework import verify_framework
from ja.harness.verifiers.friction import verify_friction
from ja.harness.verifiers.markov import verify_markov
from ja.harness.verifiers.paths import verify_paths
from ja.harness.verifiers.truth import verify_truth
from ja.reports.render import rebuild_check

JOURNEYS = ("eventos", "portada", "articulos", "guia")
NOW = "2026-07-31"
METRICS_EXTRA = Path("metrics.extra.json")
SEQ = Path("harness/seq.json")  # semana anterior, la actual y la actual otra vez
SEQ_JOURNEY = "eventos"
SEQ_WEEKS = 2


def write_metrics_extra(statuses: Counter[str], timings: Counter[str]) -> None:
    extra: dict[str, float] = {
        "planted_truth_recovered": statuses["recovered"],
        "planted_truth_total": sum(statuses.values()),
        "planted_truth_masked": statuses["masked"],
        "planted_truth_weak": statuses["weak"],
        **{f"stage_secs_{k}": round(v, 4) for k, v in sorted(timings.items())},
    }
    METRICS_EXTRA.write_text(json.dumps({"extra": extra}, indent=2) + "\n", encoding="utf-8")
    print(f"escrito {METRICS_EXTRA.as_posix()}: {extra}")


def run(journey: str, out: Path) -> Path:
    target = out / journey
    run_pipeline(f"configs/{journey}.json", target, [{"run": {"now": NOW}}])
    return target


def history(journey: str, first: Path, out: Path, timings: Counter[str]) -> list[str]:
    """`check-window` de la corrida y, en `SEQ_JOURNEY`, `--seq` en una carpeta limpia + `check-history`."""
    failures: list[str] = []
    checks = [("check-window", lambda: check_window(first))]
    if journey == SEQ_JOURNEY:
        target = out / "seq" / journey
        shutil.rmtree(target, ignore_errors=True)  # la secuencia empieza sin historial
        t0 = time.perf_counter()
        for step in json.loads(SEQ.read_text(encoding="utf-8")):
            run_pipeline(f"configs/{journey}.json", target, [{"run": {"now": NOW}}, step])
        timings.update({"seq": time.perf_counter() - t0})
        checks.append(("check-history", lambda: check_history(first, target, SEQ_WEEKS)))
    for name, check in checks:
        ok, report = check()
        print(f"== {journey} · {name}")
        print("\n".join(report))
        if not ok:
            failures.append(f"{journey}/{name}")
    return failures


def rebuild(journey: str, run_dir: Path) -> list[str]:
    """`ja rebuild-check` de las páginas de la corrida: cada HTML sale de su JSON."""
    results = rebuild_check(run_dir / "reports")
    print(f"== {journey} · rebuild-check")
    for name, ok, detail in results:
        print(f"{'OK' if ok else 'DIFF'} {name}: {detail}")
    ok = bool(results) and all(r[1] for r in results)
    print("RESULT: ALL IDENTICAL" if ok else "RESULT: PAGES DIFFER")
    return [] if ok else [f"{journey}/rebuild-check"]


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
    statuses: Counter[str] = Counter()
    timings: Counter[str] = Counter()
    for journey in JOURNEYS:
        first = run(journey, out / "a")
        if args.update:
            print(f"golden actualizado: {write_golden(first, Path('harness/golden') / journey).as_posix()}")
            continue
        checks: list[tuple[str, Path, Path]] = []
        if args.golden or do_all:
            checks.append(("golden", Path("harness/golden") / journey, first))
            verifiers = {
                "builder": verify_builder,
                "friction": verify_friction,
                "markov": verify_markov,
                "paths": verify_paths,
                **({"framework": verify_framework} if journey == "guia" else {}),  # el único con marco
            }
            for name, verify in verifiers.items():
                ok, report = verify(first)
                print(f"== {journey} · verify {name}")
                print("\n".join(report))
                if not ok:
                    failures.append(f"{journey}/verify-{name}")
            ok, report, effects = verify_truth(first)
            print(f"== {journey} · verify truth")
            print("\n".join(report))
            statuses.update(e.status for e in effects)
            timings.update(json.loads((first / "run.json").read_text(encoding="utf-8"))["timings_secs"])
            if not ok:
                failures.append(f"{journey}/verify-truth")
            failures += history(journey, first, out, timings)
        if args.determinism or do_all:
            checks.append(("determinism", first, run(journey, out / "b")))
        if checks:
            failures += rebuild(journey, first)
        for name, a, b in checks:
            for what, (identical, report) in (
                ("", compare(a, b, skip_reports=True)),
                ("-reports", compare_reports(a, b)),
            ):
                print(f"== {journey} · {name}{what}")
                print("\n".join(report))
                if not identical:
                    failures.append(f"{journey}/{name}{what}")
    if statuses:
        write_metrics_extra(statuses, timings)
    if failures:
        print(f"FALLÓ: {', '.join(failures)}")
        return 1
    print("regression: OK")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    sys.exit(main())
