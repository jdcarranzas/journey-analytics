"""CLI `ja`."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Annotated, Any

import typer

from ja import __version__
from ja.config import ConfigError, Journey, load_config

app = typer.Typer(name="ja", help="Journey Analytics: motor de análisis de journeys.", no_args_is_help=True)

SetOption = Annotated[
    list[str] | None,
    typer.Option(
        "--set", help="JSON que se mezcla (deep merge) sobre la config antes de validar. Repetible."
    ),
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
def run() -> None:
    """Corre el pipeline completo (pendiente)."""
    typer.echo("ja run: pendiente")


@app.command()
def compare() -> None:
    """Compara dos corridas tabla por tabla (pendiente)."""
    typer.echo("ja compare: pendiente")
