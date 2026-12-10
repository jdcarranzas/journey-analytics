# Harness

Red de seguridad del motor (spec [08](../docs/spec/08-harness.md)).

## Datos sintéticos (`harness/synthetic/`)

```bash
uv run ja synth                       # regenera los 4 parquet y sus _truth.json (semilla y fecha base fijas)
uv run ja synth --seed 7 --base-date 2025-01-06 --out out/synth   # otra semilla / fecha base
```

- Determinista: sin reloj del sistema ni azar global (`rng_for(seed, "synthetic/<journey>")`). Un test regenera todo y
  exige el mismo hash que los archivos versionados.
- `<journey>_truth.json`:
  - `clean`: filas, sesiones y usuarios antes de plantar problemas; empates en el mismo segundo (`same_second_rows`) y
    recargas en el mismo segundo (`same_second_same_state_rows`) de las filas limpias.
  - `quality`: cantidad exacta de cada problema plantado (filas disjuntas): duplicados idénticos, llaves nulas, timestamps
    nulos/ilegibles/futuros, nodos vacíos, placeholders, espacios, variantes de mayúsculas, tiempos negativos y > 1 día,
    `event_id` repetido entre sesiones, una sesión con dos usuarios y columnas extra.
  - `effects`: los efectos de spec 08 §2.1 que tiene el journey, con qué se espera que el motor encuentre y lo observado.
- Los días de pico (2026-06-17) y faltante (2026-05-12) y la semana de deriva (2026-06-29) caen dentro de la ventana de
  90 días que termina el 2026-07-31.

## Correr y comparar

```bash
uv run ja run configs/eventos.json --out out/eventos --now 2026-07-31      # tables/*.parquet + run.json
uv run ja run configs/eventos.json --out out/e30 --window 30 --set '{"run":{"sample_pct":10}}'
uv run ja compare harness/golden/eventos out/eventos                      # RESULT: ALL IDENTICAL
uv run ja compare out/a out/b --atol 1e-9                                 # tolerancia para columnas float
just regression                                                           # golden + determinismo, 4 journeys
just golden-update                                                        # reescribe harness/golden/ (ver abajo)
```

- `run.json` (`ja-run/1`): config efectiva, versión, `run_ts` (`--run-ts` para fijarlo), `now`, inicio/fin de datos, ventana,
  filas por tabla, filas descartadas por motivo (`source`) y tiempos por etapa (`timings_secs`).
- `ja compare a b`: cada lado es una corrida (`tables/`) o un golden (`golden.json`). Ordena cada tabla por su llave
  (`events`: usuario, sesión, `hit_idx`; `runs`: …, `run_idx`; `sessions`: usuario, sesión; `node_ranking`: `node`) y compara
  esquema y contenido. Imprime tablas y columnas que difieren y hasta 5 filas de ejemplo (si ambos lados tienen las tablas).
  Código de salida 1 si algo difiere.

## Golden master (`harness/golden/<journey>/golden.json`)

Un hash por columna y por tabla (esquema + contenido ordenado por llave) y las filas de cada tabla; no se versionan parquet de
salida. Las tablas completas de la corrida de CI quedan como artefacto `golden-run-tables` del job `golden`.

Regla de oro (spec 08 §1): un cambio de código deja **todas** las tablas idénticas, salvo que busque cambiarlas. En ese caso el
PR dice qué tablas cambian y por qué, y corre `just golden-update` en el mismo PR.

## En CI

| Job | Qué corre |
|---|---|
| `golden` | `scripts/regression.py --golden`: los 4 journeys contra `harness/golden/` |
| `determinism` | `scripts/regression.py --determinism`: cada journey dos veces seguidas → `ALL IDENTICAL` |
