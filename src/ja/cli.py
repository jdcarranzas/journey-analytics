"""CLI `ja`."""

from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Any

import typer

from ja import __version__
from ja.config import ConfigError, Journey, load_config

app = typer.Typer(name="ja", help="Journey Analytics: motor de análisis de journeys.", no_args_is_help=True)

SetOption = Annotated[
    list[str] | None,
    typer.Option("--set", help="JSON que se mezcla (deep merge) sobre la config antes de validar. Repetible."),
]


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"ja {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option("--version", callback=_version_callback, is_eager=True, help="Muestra la versión."),
    ] = False,
) -> None:
    """Journey Analytics."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def parse_overrides(values: list[str] | None) -> list[dict[str, Any]]:
    overrides: list[dict[str, Any]] = []
    for value in values or []:
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as exc:
            raise typer.BadParameter(f"--set no es JSON válido: {exc.msg}") from exc
        if not isinstance(parsed, dict):
            raise typer.BadParameter("--set debe ser un objeto JSON")
        overrides.append(parsed)  # pyright: ignore[reportUnknownArgumentType]
    return overrides


def load_or_exit(config: str, overrides: list[dict[str, Any]]) -> Journey:
    try:
        return load_config(config, overrides)
    except ConfigError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from exc


@app.command()
def validate(config: str, set_: SetOption = None) -> None:
    """Valida una config e imprime el tipo de journey y los derivados."""
    journey = load_or_exit(config, parse_overrides(set_))
    d = journey.derived
    typer.echo(f"journey_id: {journey.config.journey_id}")
    typer.echo(f"journey_kind: {d.journey_kind}")
    typer.echo(f"structural_nodes: {list(d.structural_nodes)}")
    typer.echo(f"key_exclude: { {k: list(v) for k, v in d.key_exclude.items()} }")
    typer.echo(f"protected_nodes: {list(d.protected_nodes)}")
    typer.echo(f"segments_all: {list(d.segments_all)}")
    typer.echo(f"terminals: { {k: list(v) for k, v in d.terminals.items()} }")
    typer.echo("OK")


@app.command()
def synth(
    out: Annotated[Path, typer.Option(help="Carpeta de salida.")] = Path("harness/synthetic"),
    seed: Annotated[int, typer.Option(help="Semilla del generador.")] = 20261210,
    base_date: Annotated[str, typer.Option(help="Primer día de datos (YYYY-MM-DD).")] = "2026-03-01",
    days: Annotated[int, typer.Option(help="Días de datos.")] = 153,
    journey: Annotated[list[str] | None, typer.Option(help="Solo estos journeys (repetible).")] = None,
) -> None:
    """Genera los parquet sintéticos y su verdad plantada (`<journey>_truth.json`)."""
    from ja.harness.synthetic import JOURNEYS, SynthOptions, generate_all

    opts = SynthOptions(seed=seed, base_date=date.fromisoformat(base_date), n_days=days)
    for path in generate_all(out, opts, tuple(journey) if journey else JOURNEYS):
        typer.echo(f"escrito {path.as_posix()}")


@app.command()
def run(
    config: str,
    out: Annotated[Path, typer.Option("--out", help="Carpeta de salida (tables/ y run.json).")],
    set_: SetOption = None,
    window: Annotated[int | None, typer.Option("--window", help="Sobreescribe analysis.window_days.")] = None,
    now: Annotated[str | None, typer.Option("--now", help="Sobreescribe run.now (YYYY-MM-DD o fecha y hora).")] = None,
    run_ts: Annotated[str | None, typer.Option("--run-ts", help="Momento de la corrida (inyectable).")] = None,
    seq: Annotated[
        Path | None, typer.Option("--seq", help="JSON con una lista de sobreescrituras: una corrida por cada una.")
    ] = None,
) -> None:
    """Corre el pipeline completo y guarda tablas, run.json y tiempos por etapa."""
    from ja.builder import BuilderCheckError
    from ja.friction import MarkovCheckError
    from ja.harness.run import run_pipeline

    overrides = parse_overrides(set_)
    if window is not None:
        overrides.append({"analysis": {"window_days": window}})
    if now is not None:
        overrides.append({"run": {"now": now}})
    steps: list[dict[str, Any]] = _seq_steps(seq) if seq else [{}]
    for step in steps:
        load_or_exit(config, [*overrides, step])
    for i, step in enumerate(steps, 1):
        try:
            info = run_pipeline(config, out, [*overrides, step], datetime.fromisoformat(run_ts) if run_ts else None)
        except (BuilderCheckError, MarkovCheckError) as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(code=3) from exc
        tables = ", ".join(f"{name}={rows}" for name, rows in info["tables"].items())
        prefix = f"[{i}/{len(steps)} · {info['data_end'][:10]}] " if seq else ""
        typer.echo(f"{prefix}{info['journey_id']}: {tables} -> {out.as_posix()}")


def _seq_steps(path: Path) -> list[dict[str, Any]]:
    """`--seq`: una lista JSON de objetos; cada uno se mezcla sobre la config (después de `--set`) en su corrida."""
    try:
        steps: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise typer.BadParameter(f"--seq: {exc}") from exc
    if not isinstance(steps, list) or not steps or not all(isinstance(x, dict) for x in steps):  # pyright: ignore[reportUnknownVariableType]
        raise typer.BadParameter("--seq debe ser una lista JSON no vacía de objetos")
    return [dict(x) for x in steps]  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]


@app.command("check-history")
def check_history_cmd(
    base: str,
    seq: str,
    weeks: Annotated[int | None, typer.Option(help="Fotos por tabla que debe tener la secuencia.")] = None,
) -> None:
    """Historial de una salida `--seq` contra una corrida sola de la última fecha: `RESULT: OK` o los problemas."""
    from ja.harness.history_checks import check_history

    ok, report = check_history(base, seq, weeks)
    typer.echo("\n".join(report))
    raise typer.Exit(code=0 if ok else 1)


@app.command("check-window")
def check_window_cmd(run_dir: str) -> None:
    """Explore, Friction, Paths y el marco solo cuentan sesiones de la ventana; el Builder, toda la historia."""
    from ja.harness.history_checks import check_window

    ok, report = check_window(run_dir)
    typer.echo("\n".join(report))
    raise typer.Exit(code=0 if ok else 1)


@app.command()
def compare(
    a: str,
    b: str,
    atol: Annotated[float, typer.Option("--atol", help="Tolerancia absoluta para columnas float.")] = 0.0,
    skip_reports: Annotated[bool, typer.Option("--skip-reports", help="No compara las páginas resumidas.")] = False,
) -> None:
    """Compara dos corridas (o un golden y una corrida) tabla por tabla y página por página."""
    from ja.harness.compare import compare as compare_runs

    identical, report = compare_runs(a, b, atol, skip_reports)
    typer.echo("\n".join(report))
    if not identical:
        raise typer.Exit(code=1)


@app.command("compare-reports")
def compare_reports_cmd(a: str, b: str) -> None:
    """Compara el contenido de las páginas resumidas (KPIs, oraciones, tarjetas, datos), sin mirar el estilo."""
    from ja.harness.reports import compare_reports

    identical, report = compare_reports(a, b)
    typer.echo("\n".join(report))
    if not identical:
        raise typer.Exit(code=1)


@app.command()
def golden(run_dir: str, golden_dir: str) -> None:
    """Escribe el golden master (hashes por tabla y columna + filas) desde una corrida."""
    from ja.harness.compare import write_golden

    typer.echo(f"escrito {write_golden(run_dir, golden_dir).as_posix()}")


@app.command("rebuild-check")
def rebuild_check_cmd(directory: str) -> None:
    """Reconstruye cada página HTML de la carpeta solo desde su JSON embebido y exige el mismo HTML byte por byte."""
    from ja.reports.render import rebuild_check

    results = rebuild_check(directory)
    for name, ok, detail in results:
        typer.echo(f"{'OK' if ok else 'DIFF'} {name}: {detail}")
    bad = sum(not ok for _, ok, _ in results)
    if not results:
        typer.echo(f"RESULT: no hay páginas en {directory}")
    else:
        typer.echo("RESULT: ALL IDENTICAL" if bad == 0 else f"RESULT: {bad} PAGE(S) DIFFER")
    raise typer.Exit(code=0 if results and bad == 0 else 1)


verify_app = typer.Typer(help="Verificadores independientes (spec 08 §4).", no_args_is_help=True)
app.add_typer(verify_app, name="verify")


@verify_app.command("builder")
def verify_builder_cmd(
    run_dir: str,
    truth: Annotated[str | None, typer.Option(help="`_truth.json` (por defecto, junto a la fuente).")] = None,
) -> None:
    """Recalcula events, runs y sessions en Python puro y compara con la corrida: exige 0 diferencias."""
    from ja.harness.verifiers import verify_builder

    ok, report = verify_builder(run_dir, truth)
    typer.echo("\n".join(report))
    raise typer.Exit(code=0 if ok else 1)


@verify_app.command("friction")
def verify_friction_cmd(run_dir: str) -> None:
    """Recalcula la fricción por página (`ALL`) en Python puro desde `runs` y compara: exige 0 diferencias."""
    from ja.harness.verifiers.friction import verify_friction

    ok, report = verify_friction(run_dir)
    typer.echo("\n".join(report))
    raise typer.Exit(code=0 if ok else 1)


@verify_app.command("markov")
def verify_markov_cmd(run_dir: str) -> None:
    """Recalcula la absorción de Markov (`ALL`) por eliminación directa de estados y compara: exige 0 diferencias."""
    from ja.harness.verifiers.markov import verify_markov

    ok, report = verify_markov(run_dir)
    typer.echo("\n".join(report))
    raise typer.Exit(code=0 if ok else 1)


@verify_app.command("paths")
def verify_paths_cmd(run_dir: str) -> None:
    """Recalcula las rutas (`ALL`) y el removal effect de la meta primaria en Python puro y compara: 0 diferencias."""
    from ja.harness.verifiers.paths import verify_paths

    ok, report = verify_paths(run_dir)
    typer.echo("\n".join(report))
    raise typer.Exit(code=0 if ok else 1)


@verify_app.command("framework")
def verify_framework_cmd(run_dir: str) -> None:
    """Recalcula las columnas del marco por sesión y sus vistas (`ALL`) en Python puro y compara: 0 diferencias."""
    from ja.harness.verifiers.framework import verify_framework

    ok, report = verify_framework(run_dir)
    typer.echo("\n".join(report))
    raise typer.Exit(code=0 if ok else 1)


@verify_app.command("truth")
def verify_truth_cmd(
    run_dir: str,
    truth: Annotated[str | None, typer.Option(help="`_truth.json` (por defecto, junto a la fuente).")] = None,
) -> None:
    """Compara la salida con la verdad plantada: recovered / masked / weak / missed por efecto."""
    from ja.harness.verifiers.truth import verify_truth

    ok, report, _ = verify_truth(run_dir, truth)
    typer.echo("\n".join(report))
    raise typer.Exit(code=0 if ok else 1)
