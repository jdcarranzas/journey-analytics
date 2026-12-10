"""Avisa (sin fallar) de módulos > 400 líneas y funciones > 60 líneas en src/."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

MAX_MODULE_LINES = 400
MAX_FUNCTION_LINES = 60


def main(root: str = "src") -> int:
    warnings = 0
    for path in sorted(Path(root).rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        n_lines = len(text.splitlines())
        if n_lines > MAX_MODULE_LINES:
            print(f"::warning file={path}::{path} tiene {n_lines} líneas (> {MAX_MODULE_LINES})")
            warnings += 1
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.end_lineno is not None:
                length = node.end_lineno - node.lineno + 1
                if length > MAX_FUNCTION_LINES:
                    print(
                        f"::warning file={path},line={node.lineno}::{node.name} tiene {length} líneas "
                        f"(> {MAX_FUNCTION_LINES})"
                    )
                    warnings += 1
    print(f"{warnings} aviso(s) de tamaño")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
