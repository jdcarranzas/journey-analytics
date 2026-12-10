# Comandos del proyecto. `just check` corre lo mismo que CI (etapas 1–6 del estándar).
set windows-shell := ["powershell.exe", "-NoLogo", "-NoProfile", "-Command"]

default: check

# Etapas 1–6 del estándar: higiene, formato, lint, tipos, tests y regresión
check: hygiene format lint types test regression

hygiene:
    uv run python scripts/check_large_files.py
    uv run python scripts/check_module_size.py src

format:
    uv run ruff format --check .

lint:
    uv run ruff check .

types:
    uv run pyright

test:
    uv run pytest

# Verificador del Builder, golden master y determinismo de los 4 journeys sintéticos
regression:
    uv run python scripts/regression.py

# Reescribe harness/golden/ (solo si el PR explica qué tablas cambian y por qué)
golden-update:
    uv run python scripts/regression.py --update
