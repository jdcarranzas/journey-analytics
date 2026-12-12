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
    `event_id` repetido entre sesiones, una sesión con dos usuarios y columnas extra. Desde el generador v2, también
    `same_second_same_state_rows` **observable**: las recargas en el mismo segundo después de plantar los problemas,
    como las ve el Builder antes del tope de nodos. Los parquet no cambiaron (test de hash).
  - `effects`: los efectos de spec 08 §2.1 que tiene el journey, con qué se espera que el motor encuentre y lo observado.
- Los días de pico (2026-06-17) y faltante (2026-05-12) y la semana de deriva (2026-06-29) caen dentro de la ventana de
  90 días que termina el 2026-07-31.
- **Día faltante = pérdida de datos** (generador v3): las visitas que lo tocan no se registran; no se corren al día
  siguiente (antes inflaban el 2026-05-13).
- **Páginas plantadas dentro del tope** (generador v3): `JourneySpec.node_cap` = `nodes.top_n_by_users` de la config (un
  test los compara). El generador ordena las páginas por usuarios, como el tope del Builder, y falla si una página de la
  que depende un efecto quedaría en `other_label`.

## Correr y comparar

```bash
uv run ja run configs/eventos.json --out out/eventos --now 2026-07-31      # tables/*.parquet + run.json
uv run ja run configs/eventos.json --out out/e30 --window 30 --set '{"run":{"sample_pct":10}}'
uv run ja compare harness/golden/eventos out/eventos                      # RESULT: ALL IDENTICAL
uv run ja compare out/a out/b --atol 1e-9                                 # tolerancia para columnas float
uv run ja verify builder out/eventos                                      # RESULT: 0 DIFFERENCES
uv run ja verify truth out/eventos                                        # RESULT: 18/18 recovered · 0 masked · 0 missed
just regression                                                           # verificador + golden + determinismo, 4 journeys
just golden-update                                                        # reescribe harness/golden/ (ver abajo)
```

- `run.json` (`ja-run/1`): config efectiva, versión, `run_ts` (`--run-ts` para fijarlo), `now`, inicio/fin de datos, ventana,
  filas por tabla, filas descartadas por motivo (`source`) y tiempos por etapa (`timings_secs`).
- `ja compare a b`: cada lado es una corrida (`tables/`) o un golden (`golden.json`). Ordena cada tabla por su llave
  (`events`: usuario, sesión, `hit_idx`; `runs`: …, `run_idx`; `sessions`: usuario, sesión; `node_ranking`: `node`) y compara
  esquema y contenido. Imprime tablas y columnas que difieren y hasta 5 filas de ejemplo (si ambos lados tienen las tablas).
  Código de salida 1 si algo difiere.

## Verificador independiente del Builder (`ja verify builder <dir>`)

Segunda implementación en Python puro (`ja.harness.verifiers`, sin Polars ni `ja.builder`; Polars solo lee los parquet) que
recalcula desde los hits de `events` (spec 08 §4.1) y exige **0 diferencias**:

- `events`: orden dentro de la sesión (timestamp → `order_tiebreak` → `event_id`) y derivados (`hit_idx`, vecinos,
  `secs_to_next` con respaldo del `dwell`, `is_entry`, `same_ts_as_prev`).
- `runs` y `sessions`: todas sus columnas (colapso, `start_at`, revisitas, ping-pong, metas, flags, retornos con censura,
  retornos dirigidos, `visit_type`, segmentos con top + `Other`).
- Verdad plantada (`<fuente>_truth.json`): filas leídas y eliminadas por motivo (`run.json` → `source`) y lo marcado en
  `events` (`_MISSING`, espacios, variantes de mayúsculas, `dwell` negativo o > 1 día, `event_id` repetido, sesión con dos
  usuarios, empates en el mismo segundo) y sesiones sin nodo de inicio. `same_second_same_state_rows` lo compara el
  chequeo de Explore (`tests/explore/test_card.py`), que usa el nodo antes del tope.

Necesita `output.persist = full` (tabla `events`). Código de salida 1 si hay diferencias. Los tests mutan una corrida real
(una celda o una fila) y exigen que el verificador lo detecte.

## Verdad plantada de Explore (`ja verify truth <dir>`)

Compara las tablas de Explore de una corrida con `<fuente>_truth.json` (`ja.harness.verifiers.truth`) y lista cada efecto:

| Efecto | Recuperado si |
|---|---|
| `quality.<conteo>` (15 por journey) | la `note` del chequeo de la data card empieza con el número plantado (p. ej. `82 of …`) |
| `missing_day` (2026-05-12) | `eda_daily.is_missing` |
| `spike_day` (2026-06-17) | `eda_daily.is_anomalous` con `sessions_z` > 3.5 |
| `drift_week` (2026-06-29) | `eda_navigation_drift.is_drift_week` con `top_drift_node` = la página de origen |

Estados: `recovered`, `masked` (no se puede ver con la config: la deriva apunta a una página que el tope de nodos agrupa
en `other_label`, como "Artículo 30" en `articulos`) y `missed`. Código de salida 1 si algo sale `missed`.

Resultado actual: 18/18 en los 4 journeys, **72/72**. La deriva de `articulos` salía `masked` hasta el generador v3.

## Golden master (`harness/golden/<journey>/golden.json`)

Un hash por columna y por tabla (esquema + contenido ordenado por llave) y las filas de cada tabla; no se versionan parquet de
salida.

Regla de oro (spec 08 §1): un cambio de código deja **todas** las tablas idénticas, salvo que busque cambiarlas. En ese caso el
PR dice qué tablas cambian y por qué, y corre `just golden-update` en el mismo PR.

## En CI

El job `regression` del estándar (`ci-standard`) corre `just regression` = `scripts/regression.py`. En local, `just check`
corre las etapas 1–6 del estándar e **incluye** `just regression` después de los tests. Por cada journey:

| Paso | Qué exige |
|---|---|
| verify builder | `RESULT: 0 DIFFERENCES` (incluida la verdad plantada) |
| verify truth | ningún efecto de Explore `missed` |
| golden | la corrida contra `harness/golden/` → `ALL IDENTICAL` |
| determinism | dos corridas seguidas → `ALL IDENTICAL` |

`just regression` escribe además `metrics.extra.json` (estándar §9, no versionado), y lo escribe aunque algo falle:

- `planted_truth_recovered`, `planted_truth_total` y `planted_truth_masked`, sumados en los 4 journeys;
- `stage_secs_<etapa>`, la suma de `run.json` → `timings_secs`.

El job `regression` del estándar lo sube como artefacto `metrics-extra`, y `metrics` lo agrega a `portfolio-metrics.json`
en `extra`.
