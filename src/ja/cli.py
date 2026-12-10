"""CLI `ja`."""

from __future__ import annotations

from typing import Annotated

import typer

from ja import __version__

app = typer.Typer(name="ja", help="Journey Analytics: motor de análisis de journeys.", no_args_is_help=True)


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


@app.command()
def run() -> None:
    """Corre el pipeline completo (pendiente)."""
    typer.echo("ja run: pendiente")


@app.command()
def compare() -> None:
    """Compara dos corridas tabla por tabla (pendiente)."""
    typer.echo("ja compare: pendiente")
