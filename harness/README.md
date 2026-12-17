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
- **Costo detectable en portada** (generador v4): tras volver desde Comparador, la sesión sale 12× más (3× en los otros
  journeys, que tienen sesiones más largas); Comparador recibe más llegadas y su avance va sobre todo a Noticias.
- **Marco de etapas en guia** (generador v5, JA-50): la acción siguiente (Asesoría) pesa 2.5× en la sesión que entra
  por una etapa avanzada (Serie: Comparar o Siguientes pasos) y 2.5× después del asistente. Glosario sale 10× más tras
  volver, para que su costo quede claro con el nuevo azar. Los otros 3 parquet son iguales (test de hash).

## Correr y comparar

```bash
uv run ja run configs/eventos.json --out out/eventos --now 2026-07-31      # tables/*.parquet + reports/ + run.json
uv run ja run configs/eventos.json --out out/e30 --window 30 --set '{"run":{"sample_pct":10}}'
uv run ja compare harness/golden/eventos out/eventos                      # RESULT: ALL IDENTICAL
uv run ja compare out/a out/b --atol 1e-9                                 # tolerancia para columnas float
uv run ja compare-reports harness/golden/eventos out/eventos              # solo el contenido de las páginas
uv run ja rebuild-check out/eventos/reports                               # cada HTML sale de su JSON
uv run ja verify builder out/eventos                                      # RESULT: 0 DIFFERENCES
uv run ja verify friction out/eventos                                     # RESULT: 0 DIFFERENCES
uv run ja verify markov out/eventos                                       # RESULT: 0 DIFFERENCES
uv run ja verify paths out/eventos                                        # RESULT: 0 DIFFERENCES
uv run ja verify framework out/guia                                       # RESULT: 0 DIFFERENCES (journeys con marco)
uv run ja verify truth out/eventos                                        # RESULT: 23/23 recovered · 0 masked · 0 weak · 0 missed
just regression                                                           # verificadores + rebuild-check + golden + determinismo (tablas y páginas), 4 journeys
just golden-update                                                        # reescribe harness/golden/ (ver abajo)
```

- `run.json` (`ja-run/1`): config efectiva, versión, `run_ts` (`--run-ts` para fijarlo), `now`, inicio/fin de datos, ventana,
  filas por tabla, filas descartadas por motivo (`source`) y tiempos por etapa (`timings_secs`).
- `ja compare a b`: cada lado es una corrida (`tables/`) o un golden (`golden.json`). Ordena cada tabla por su llave
  (`events`: usuario, sesión, `hit_idx`; `runs`: …, `run_idx`; `sessions`: usuario, sesión; `node_ranking`: `node`) y compara
  esquema y contenido. Imprime tablas y columnas que difieren y hasta 5 filas de ejemplo (si ambos lados tienen las tablas).
  Código de salida 1 si algo difiere. Compara también el contenido de las páginas resumidas, como `compare-reports`;
  `--skip-reports` lo omite.
- `ja compare-reports a b`: compara el **contenido** de las páginas resumidas (`reports/<stage>.json` o los hashes del
  golden), partido en piezas: `header`, `kpis.N`, `see.N`, `blocks.B.cards.C` (con los datos de sus gráficos) y `foot`.
  Dice qué piezas difieren y, entre dos corridas, hasta 5 valores con su ruta (`kpis.0.value: 7892 -> 7893`). El HTML y
  el estilo no entran: un cambio de solo estilo deja `ALL IDENTICAL`. Salida: `OK report <stage>` / `DIFF report
  <stage>` y `RESULT: ALL IDENTICAL` o `N PAGE(S) DIFFER`.
- `ja rebuild-check <dir>`: renderiza cada HTML de `dir` solo desde su JSON embebido y exige el mismo HTML byte por byte.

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

## Verificador independiente de Friction (`ja verify friction <dir>`)

Segunda implementación de la fricción por página (`ja.harness.verifiers.friction`), en Python puro y sin código de
`ja.friction`. Rehace la ventana desde `run.json` (`data_end`, `window_days`) y las rutas de cada sesión desde `runs`.
Recalcula, en `ALL`:

- llegadas y los tres resultados (vuelve a algo visto / sale / avanza);
- rebote al origen, otro backtrack y rebote rápido (< 10 s);
- la referencia de contenido (sin nodos estructurales, que recalcula desde la config) y `friction_tier` con su propio Wilson.

Exige **0 diferencias** contra `step_metrics`. Los tests mutan una celda de `step_metrics` y exigen que lo detecte.

## Verificador independiente del Markov (`ja verify markov <dir>`)

Segunda implementación de la absorción (`ja.harness.verifiers.markov`), en Python puro, sin numpy y sin código de
`ja.friction`. Rehace las transiciones de `ALL` desde `runs`, con cada sesión cortada en su primer terminal, y calcula la
absorción por **eliminación directa de estados**, sin la matriz fundamental. Exige **0 diferencias** (1e-9) contra
`markov_absorption` en `ALL`: cada probabilidad por terminal y los pasos esperados. Los tests mutan una celda de cada columna
y quitan un estado, y exigen que lo detecte.

## Verificador independiente de Paths (`ja verify paths <dir>`)

Segunda implementación de las rutas y del crédito (`ja.harness.verifiers.paths`), en Python puro y sin código de
`ja.paths`. Rehace la ventana y las rutas de cada sesión desde `runs`, y la config desde `run.json`. En `ALL`:

- por meta (la primaria y cada `return`, sin las sesiones censuradas): la clave de cada sesión (descubrimiento sin
  `key_exclude`, agrupación, colapso, corte con "…") y, por ruta, `route_steps`, `sessions`, `users`, `goal_sessions`,
  `goal_rate`, `base_rate` y `efficiency_tier`, con su propio Wilson;
- de la meta primaria, el `removal_effect` de cada página **quitándola de verdad**: lo que iba a ella va a `Exit site`
  y se vuelve a absorber por eliminación de estados, con las funciones de `ja verify markov`. El motor usa la matriz
  fundamental: son dos caminos distintos al mismo número.

Exige **0 diferencias** (1e-9) contra `path_summary` y `attribution`. Los tests mutan una celda de cada tabla (`sessions`,
`goal_rate`, `efficiency_tier`, `removal_effect`) y quitan una ruta, y exigen que lo detecte.

## Verificador independiente del marco (`ja verify framework <dir>`)

Segunda implementación del marco de etapas (`ja.harness.verifiers.framework`), en Python puro y sin código de
`ja.framework`. Desde los pasos de `runs` con su `dwell_run` y la config de `run.json`:

- por sesión, en toda la historia: `entry_group`, `entry_stage`, `max_stage`, `stage_gain`, `stage_moves_back`,
  `read_pages`, `reached_next_action`, `next_action_step`, `consumer_state`, `assist_mode` y `journey_type`;
- en `ALL`, sobre la ventana: cada fila de `framework_summary` y la de `framework_returns`, con su propio Wilson.

Exige **0 diferencias** (1e-9). Un journey sin marco da 0 diferencias sin mirar nada. Los tests cambian un tipo de
journey, un retroceso, una tasa y un conteo de `framework_returns`, y exigen que lo detecte.

## Verdad plantada (`ja verify truth <dir>`)

Compara las tablas de Explore, Friction y Paths de una corrida con `<fuente>_truth.json` (`ja.harness.verifiers.truth`) y lista cada efecto:

| Efecto | Recuperado si |
|---|---|
| `quality.<conteo>` (15 por journey) | la `note` del chequeo de la data card empieza con el número plantado (p. ej. `82 of …`) |
| `missing_day` (2026-05-12) | `eda_daily.is_missing` |
| `spike_day` (2026-06-17) | `eda_daily.is_anomalous` con `sessions_z` > 3.5 |
| `drift_week` (2026-06-29) | `eda_navigation_drift.is_drift_week` con `top_drift_node` = la página de origen |
| `friction_with_cost` | `step_metrics.friction_reading = friction` en `ALL` para la página plantada con costo |
| `backtrack_without_cost` | `step_metrics.friction_reading = navigation` en `ALL` para la página plantada sin costo |
| `goal_booster` (solo eventos) | `step_metrics.p_goal` de la página plantada es el mayor entre las páginas de contenido en `ALL` |
| `goal_booster_credit` (solo eventos) | `attribution.removal_effect_per_reach` de la página plantada es el mayor entre las de contenido (`ALL`, meta primaria) |
| `worse_route` (los 4) | la fila exacta de la ruta plantada en `path_summary` (`ALL`; meta primaria, o la primera `return`) es elegible y `worse` |
| `framework_entry` (solo guia) | en `framework_summary` (`ALL`, `next_action_by_entry_stage`) el IC de la etapa avanzada queda entero sobre el de la primera etapa |
| `framework_hybrid` (solo guia) | en `framework_summary` (`ALL`, `next_action_by_assist_mode`) el IC de `hybrid` queda entero sobre el de `content` |

Estados:

- `recovered`;
- `masked`: no se puede ver con la config, por ejemplo una deriva hacia una página que el tope de nodos agrupa en
  `other_label`;
- `weak`: la página con costo sale `friction_small`, con un costo significativo pero menor al mínimo de la spec; en
  el marco, la tasa queda por encima pero los IC se tocan;
- `missed`.

Código de salida 1 solo si algo sale `missed`.

Resultado actual: **88/88** recuperados (guia suma los 2 del marco). Con el generador v3, la página con costo de portada (Comparador) salía `weak`
(−0.37 pasos contra un mínimo de 0.5); el v4 (JA-24a) planta un costo claro: −0.86 pasos, IC −1.07 a −0.66. Antes del
generador v3, la deriva de `articulos` salía `masked`.

## Historial: `--seq`, `check-history` y `check-window`

```bash
uv run ja run configs/eventos.json --out out/seq --seq harness/seq.json   # 3 corridas: 2026-07-24, 07-31, 07-31
uv run ja run configs/eventos.json --out out/base --now 2026-07-31         # la última fecha, sola
uv run ja check-history out/base out/seq --weeks 2                         # RESULT: OK
uv run ja check-window out/base                                            # RESULT: OK
```

- `check-history`: `tables/` iguales en las dos; una foto por semana (lunes a domingo) en cada tabla "foto semanal", la
  más reciente igual a la de la corrida sola; en `events_scored` y `session_scores`, ninguna sesión con filas de dos
  corridas ni repetida, y las sesiones re-puntuadas con las filas de la corrida sola; nada sobrante en `history/`.
- `check-window`: con `run.json`, las tablas de Explore, Friction, Paths y del marco cuentan solo las sesiones que
  empiezan en la ventana, y `sessions` guarda también las anteriores.
- Los tests rompen el historial a propósito (una segunda foto en la misma semana, una sesión repetida, un temporal,
  filas re-puntuadas que no son las de la última corrida) y la ventana (una sesión vieja en `session_scores`, un conteo
  de `outcome_summary`), y exigen que se detecte.

## Golden master (`harness/golden/<journey>/golden.json`)

Un hash por columna y por tabla (esquema + contenido ordenado por llave) y las filas de cada tabla; no se versionan parquet de
salida. En `reports`, por cada página resumida, el hash de su JSON y el de cada pieza (D4 de la tanda 06); el HTML no
entra en el golden.

Regla de oro (spec 08 §1): un cambio de código deja **todas** las tablas idénticas, salvo que busque cambiarlas. En ese caso el
PR dice qué tablas cambian y por qué, y corre `just golden-update` en el mismo PR.

## En CI

El job `regression` del estándar (`ci-standard`) corre `just regression` = `scripts/regression.py`. En local, `just check`
corre las etapas 1–6 del estándar e **incluye** `just regression` después de los tests. Por cada journey:

| Paso | Qué exige |
|---|---|
| verify builder | `RESULT: 0 DIFFERENCES` (incluida la verdad plantada) |
| verify friction | `RESULT: 0 DIFFERENCES` |
| verify markov | `RESULT: 0 DIFFERENCES` |
| verify paths | `RESULT: 0 DIFFERENCES` |
| verify framework (guia) | `RESULT: 0 DIFFERENCES` |
| check-window | `RESULT: OK` |
| seq + check-history (eventos) | `harness/seq.json` en `<out>/seq/eventos` (carpeta limpia) contra la corrida del golden → `RESULT: OK`, 2 fotos |
| verify truth | ningún efecto `missed` |
| rebuild-check | cada página (resumida y completa) sale de su JSON → `ALL IDENTICAL` |
| golden | la corrida contra `harness/golden/` → `ALL IDENTICAL` (tablas) |
| golden-reports | el contenido de las páginas resumidas contra `harness/golden/` → `ALL IDENTICAL` |
| determinism | dos corridas seguidas → `ALL IDENTICAL` (tablas) |
| determinism-reports | las páginas resumidas de esas dos corridas → `ALL IDENTICAL` |

`just regression` escribe además `metrics.extra.json` (estándar §9, no versionado), y lo escribe aunque algo falle:

- `planted_truth_recovered`, `planted_truth_total`, `planted_truth_masked` y `planted_truth_weak`, sumados en los 4 journeys;
- `stage_secs_<etapa>`, la suma de `run.json` → `timings_secs`.

El job `regression` del estándar lo sube como artefacto `metrics-extra`, y `metrics` lo agrega a `portfolio-metrics.json`
en `extra`.
