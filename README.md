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
uv run ja validate configs/eventos.json                                   # journey type and derived fields
uv run ja synth                                                           # regenerate synthetic data (deterministic)
uv run ja run configs/eventos.json --out out/eventos --now 2026-07-31     # tables/*.parquet + run.json
uv run ja compare harness/golden/eventos out/eventos                      # RESULT: ALL IDENTICAL
uv run ja verify builder out/eventos                                      # RESULT: 0 DIFFERENCES
```

See [`harness/README.md`](harness/README.md) for the regression harness.

## How it's tested

```bash
just check        # stages 1–6 of the shared standard: hygiene, format, lint, types, tests, regression
just regression   # only the regression: Builder verifier + golden master + determinism on the 4 synthetic journeys
```

Unit tests use hand-computed values and hypothesis properties; the synthetic data carries planted quality problems and effects
with known counts (`harness/synthetic/*_truth.json`); an independent pure-Python
re-implementation of the Builder must agree with it row by row; the golden master pins every output table by hash. CI runs
the shared standard ([`ci-standard`](https://github.com/jdcarranzas/ci-standard), profile tool).

## Project status

Early development. Done: config, synthetic data with planted truth, Builder (events, runs, sessions) and the regression harness
with its independent verifier (batch 01, JA-01…JA-09). In progress: Explore (batch 02) — daily volume against the expected
level (JA-10), the data card with source and quality checks (JA-11) and session and user profiles (JA-12). Next: page
stability, navigation drift, findings, Friction, Paths and reports. Only synthetic data is used; no real data from any
organization.
