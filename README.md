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
uv run ja run configs/eventos.json --out out/eventos --now 2026-07-31     # tables/*.parquet + reports/ + run.json
uv run ja compare harness/golden/eventos out/eventos                      # RESULT: ALL IDENTICAL
uv run ja verify builder out/eventos                                      # RESULT: 0 DIFFERENCES
uv run ja verify markov out/eventos                                       # RESULT: 0 DIFFERENCES
uv run ja verify paths out/eventos                                        # RESULT: 0 DIFFERENCES
uv run ja rebuild-check out/eventos/reports                               # each page is rebuilt from its JSON
```

`ja run` writes, per stage (Explore, Friction, Paths, and Framework for journeys with a stage framework), a
self-contained summary page (`reports/<stage>.html`, no external fonts or scripts), its JSON model (`<stage>.json`,
`ja-report/1`) and a full report (`<stage>_full.html`).

See [`harness/README.md`](harness/README.md) for the regression harness.

## How it's tested

```bash
just check        # stages 1–6 of the shared standard: hygiene, format, lint, types, tests, regression
just regression   # only the regression: independent verifiers + page rebuild + golden master + determinism on the 4 synthetic journeys
```

Unit tests use hand-computed values and hypothesis properties; the synthetic data carries planted quality problems and effects
with known counts (`harness/synthetic/*_truth.json`); an independent pure-Python
re-implementation of the Builder, the friction rates, the Markov absorption and the route ranking and page credit must
agree with the engine; the golden master pins every output table and the content of every summary page by hash; every number on a summary
page is traced back to its table and column. CI runs
the shared standard ([`ci-standard`](https://github.com/jdcarranzas/ci-standard), profile tool).

## Project status

Early development. Done: config, synthetic data with planted truth, Builder, Explore, Friction (depth, friction and its cost,
engagement, funnels, absorbing Markov chains, page network, step and session scores with out-of-sample validation), Paths
(route ranking with Wilson intervals, path diversity, removal-effect page credit with simple rules for comparison,
navigation value, user-level bootstrap intervals), reports (summary pages built only from a JSON model, full reports) and
the regression harness with its independent verifiers (batches 01–06). Next: the stage framework and weekly history. Only
synthetic data is used; no real data from any organization.
