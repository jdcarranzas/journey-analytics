# Journey Analytics

A generic, JSON-configured engine that analyzes how people move through a section of a website from hit-level navigation data.

## What it is

One engine, one JSON file per journey. For each journey it answers four questions in order:

| Stage | Question |
|---|---|
| Explore | Can we trust the data, and who visits? |
| Builder | What happened in each session? (events, steps, sessions) |
| Friction | How far do people get, and where do they get stuck? |
| Paths | Which routes and pages go hand in hand with success? |

Results are descriptive (association, not causation). The full functional specification lives in [`docs/spec/`](docs/spec/)
(in Spanish).

## Why

Adding a journey should mean writing a config file, not code. Every number comes with a comparison and an interval, and the
engine is validated against synthetic data with planted, known effects.

## How to run

Requires [uv](https://docs.astral.sh/uv/) (Python 3.12 is installed by uv).

```bash
uv sync
uv run ja --version
```

## How it's tested

```bash
uv run ruff check . && uv run ruff format --check .
uv run pyright
uv run pytest
```

CI runs the same steps on every push and pull request.

## Project status

Early development: repository skeleton (story JA-01 of batch 01). Only synthetic data is used; no real data from any
organization.
