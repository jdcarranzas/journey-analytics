# 08 · Harness local de validación

El harness es la red de seguridad del proyecto: permite cambiar el código y saber, tabla por tabla, si algo cambió sin querer.
Corre en una laptop y en GitHub Actions, sin servicios externos.

## 1. Regla de oro

> Con los mismos datos y la misma config, un cambio de código debe dejar **todas las tablas idénticas**, salvo que el cambio
> busque alterarlas. En ese caso, el PR dice qué tablas cambian y por qué, y se actualiza el golden master en el mismo PR.

## 2. Datos sintéticos (`harness/synthetic/`)

Un generador **determinista** (semilla fija, sin depender de la fecha del sistema) produce un parquet por journey:

| Journey sintético | Tipo | Qué ejercita |
|---|---|---|
| `eventos` | Con meta | Embudo con muro de login, intentos, registro directo sin descubrimiento, otros terminales |
| `portada` | Engagement | Nodo de inicio (`start_at`), flags de nodo, variantes de mayúsculas, placeholders |
| `articulos` | Engagement | Muchas páginas (> tope de 30), loops, tope de nodos |
| `guia` | Educativo | Marco de etapas, laterales, acción siguiente, nodos de asistente, lectura ≥ 30 s |

Cada fuente incluye **a propósito** los problemas que Explore debe detectar: duplicados exactos, empates en el mismo segundo,
llaves nulas, timestamps ilegibles y futuros, nodos vacíos o con espacios, tiempos negativos, días faltantes, un día con pico,
columnas extra sin usar, una sesión con dos usuarios, un `event_id` repetido entre sesiones.

### 2.1 Verdad plantada

El generador planta **efectos conocidos** y los publica en `harness/synthetic/<journey>_truth.json`, para que los tests verifiquen
que el motor los recupera:

- una página de contenido que duplica la probabilidad de llegar a la meta (debe tener el mayor `p_goal` y el mayor crédito
  por sesión que la visita, `removal_effect_per_reach`, entre las páginas de contenido; el crédito total crece con el
  tráfico y no la distingue);
- una página con ida y vuelta inflada y costo (debe salir como "Posible fricción");
- una página con ida y vuelta inflada sin costo (debe salir como "Explorando");
- una semana con un link nuevo (debe salir como semana de deriva);
- un día con pico de tráfico y un día sin datos;
- una ruta muy transitada y poco eficiente (la fila exacta de la ruta en `path_summary` debe ser elegible y `worse`).

- Marco de etapas (v5, JA-50, solo guia): la acción siguiente pesa 2.5× en la sesión que entra por una etapa avanzada
  (debe llegar más a la acción siguiente que quien entra por la primera etapa, con el IC entero por encima en
  `framework_summary`) y 2.5× después de pasar por el asistente (`hybrid` debe llegar más que `content`, igual).

Reglas del generador (v3, JA-16a; v4, JA-24a; v5, JA-50):

- Un efecto plantado tiene que poder verse con la config del journey: toda página de la que depende queda dentro del
  tope de nodos (el generador falla si no).
- La deriva es un link **nuevo** (el origen no enlazaba al destino) que mueve ~30 % de las salidas del origen esa semana.
- El día faltante es pérdida de datos: sus visitas se descartan. Un efecto que nadie plantó (como el rebote del día
  siguiente) es un error del generador.
- El costo plantado supera con margen el mínimo de la lectura (04 §3.2). El v4 lo corrige en `portada`: el IC 95 %
  completo de `friction_cost_steps` queda bajo −0.5. El v5 hace lo mismo en guia (Glosario, salida × 10): al
  cambiar el azar de guia, su costo había quedado en −0.43 pasos.
- El v5 solo cambia guia: sin marco, el generador no saca ni un número al azar de más (los otros 3 parquet son iguales,
  test de hash).

Así el proyecto se valida con evidencia: el motor encuentra lo que sabemos que está ahí.

**Lo que verifica Explore** (`ja verify truth <dir>`, JA-16):

- los conteos de calidad de `quality` (cada uno es el número de su chequeo en la data card);
- el día faltante (`is_missing`) y el día con pico (`is_anomalous`, `sessions_z` > 3.5);
- la semana de deriva (`is_drift_week` y `top_drift_node` = origen del link);
- Friction (JA-24, sobre `step_metrics` en `ALL`): la página con costo (`friction_with_cost`) sale
  `friction_reading = friction` y la página sin costo (`backtrack_without_cost`) sale `navigation`;
- Markov (JA-32, sobre `step_metrics` en `ALL`): la página que duplica la meta (`goal_booster`, en `eventos`) tiene el mayor
  `p_goal` entre las páginas de contenido;
- Paths (JA-40, en `ALL`): la misma página tiene el mayor `removal_effect_per_reach` de `attribution` entre las de
  contenido para la meta primaria (`goal_booster_credit`), y la ruta plantada (`worse_route`, los 4 journeys) es
  elegible y `worse` en `path_summary` para la meta primaria o, sin primaria, para la primera `return`.

Cada efecto sale `recovered`, `masked` (la config no permite verlo, p. ej. una deriva hacia una página fuera del tope de
nodos), `weak` (se ve en la dirección plantada sin llegar a la lectura esperada: la página con costo sale
`friction_small`) o `missed`. `just regression` falla si alguno sale `missed`; `masked` y `weak` se reportan y se
cuentan en `metrics.extra.json`.

## 3. Herramientas

| Comando | Qué hace |
|---|---|
| `ja run <config> --out <dir> [--set JSON] [--window N] [--now FECHA]` | Corre el pipeline completo y guarda tablas, reportes, JSON y tiempos por etapa |
| `ja snapshot <dir> <snap.parquet>` | Empaqueta todas las tablas de una corrida (con esquema) para comparar |
| `ja compare a b [--skip-reports] [--atol 0]` | Compara tabla por tabla y, salvo `--skip-reports`, el contenido de las páginas resumidas: `RESULT: ALL IDENTICAL` o la lista de tablas, columnas y filas que difieren (máx. 5 ejemplos) y de páginas que difieren |
| `ja compare-reports a b` | Compara el **contenido** de las páginas resumidas (KPIs, oraciones, tarjetas, datos de gráficos), sin importar el estilo, pieza por pieza (`header`, `kpis.N`, `see.N`, `blocks.B.cards.C`, `foot`); cada lado es una corrida (`reports/*.json`) o un golden (hashes). `RESULT: ALL IDENTICAL` o `N PAGE(S) DIFFER`, con hasta 5 valores cambiados entre dos corridas |
| `ja verify builder <dir>` / `ja verify friction <dir>` / `ja verify markov <dir>` / `ja verify paths <dir>` / `ja verify framework <dir>` / `ja verify truth <dir>` | Verificadores independientes del Builder, de la fricción, del Markov, de Paths y del marco (§4) / verdad plantada (§2.1) |
| `ja rebuild-check <dir>` | Reconstruye cada página HTML de la carpeta solo desde su JSON embebido y exige el mismo HTML byte por byte (`RESULT: ALL IDENTICAL` o `N PAGE(S) DIFFER`) |
| `ja check-history <base> <seq> [--weeks N]` | Verifica el historial (JA-54) de `<seq>`, una salida de `--seq`, contra `<base>`, una corrida sola de la última fecha: `tables/` iguales; por tabla "foto semanal", una foto por semana lunes–domingo (y `N` fotos), la más reciente igual a la de `<base>`; en las tablas por sesión, ninguna sesión con filas de dos corridas ni repetida, y las filas de las sesiones re-puntuadas iguales a las de `<base>`; ningún archivo sobrante en `history/`. `RESULT: OK` o `RESULT: N PROBLEM(S)` |
| `ja check-window <dir>` | Verifica la ventana (JA-54) con `run.json` (`data_end`, `window_days`): `sessions` guarda las sesiones de antes de la ventana; `window_sessions`, las sesiones de Friction (`events_scored`, `session_scores`, `outcome_summary`), de Explore (`eda_session_profile`; `eda_daily` empieza el primer día de la ventana: Explore mira todo el tráfico, también las visitas que no empiezan en `start_at`), del marco (`in_framework`) y de Paths (por meta, las sesiones observables) salen solo de la ventana. `RESULT: OK` o los problemas |
| `ja run … --seq <archivo.json>` | Lista de sobreescrituras corridas una tras otra sobre la misma salida (cada una sobre `--set` y `--now`); `harness/seq.json` = `run.now` de la semana anterior, la actual y la actual otra vez |

## 4. Verificadores independientes

Para las piezas críticas hay una **segunda implementación**, lo más simple posible (Python puro, sin el código del motor), que
recalcula sobre las mismas entradas y exige **0 diferencias**:

1. `runs` y `sessions` desde los hits (orden, colapso, revisitas, ping-pong, retornos y censura, `visit_type`).
2. Tasa de fricción y sus componentes por página (`ja verify friction`, JA-24): desde las rutas de `runs` en la ventana
   (sin `is_revisit` ni `is_pingpong`), por página en `ALL`: `arrivals`, `friction_score`, `bounce_back_rate`,
   `other_backtrack_rate`, `exit_after_arrival_rate`, `forward_rate`, `quick_bounce_rate`, `base_friction` y
   `friction_tier`. Tolerancia 1e-9.
3. Absorción del Markov por eliminación directa de estados (sin la matriz fundamental) en un grafo chico
   (`ja verify markov`, JA-32): desde las rutas de `runs` en la ventana, cortadas en su primer terminal, cada `prob` y
   `expected_steps` de `markov_absorption` en `ALL`. Tolerancia 1e-9.
4. Rutas y crédito (`ja verify paths`, JA-40): desde las rutas de `runs` en la ventana, la clave de ruta, volúmenes, tasas,
   `base_rate` y `efficiency_tier` de `path_summary` en `ALL` (todas las metas), y el `removal_effect` de la meta primaria
   quitando cada página de verdad y absorbiendo por eliminación de estados. Tolerancia 1e-9.
5. Wilson, entropía y AUC contra valores calculados a mano en tests unitarios.
6. Marco de etapas (`ja verify framework`, JA-50): desde los pasos de `runs` con su tiempo, las columnas de etapa y
   `journey_type` de cada sesión (toda la historia) y, en `ALL` sobre la ventana, cada fila de `framework_summary` y
   la de `framework_returns`, con su propio Wilson. `just regression` lo corre en guia (el único journey con marco).
   Tolerancia 1e-9.

## 5. Determinismo (lo que el harness exige)

- Todo `sort` tiene desempate explícito hasta una llave única.
- Todo azar usa un generador derivado de `run.seed` y el nombre del análisis; nunca el global.
- Ningún resultado depende del reloj: `run.now` y `run_ts` se inyectan en las corridas del harness.
- Las comunidades de la red usan un algoritmo sin azar y se numeran por nombre de página.
- Dos corridas seguidas del mismo commit dan `ALL IDENTICAL` (test en CI).

## 6. En CI

| Job | Cuándo | Qué corre |
|---|---|---|
| unit | cada push | pytest (incluye verificadores y verdad plantada en datos chicos) |
| golden | cada PR | corre los 4 journeys sintéticos y compara contra `harness/golden/` |
| determinism | cada PR | corre dos veces y compara |
| history | cada PR (dentro de `regression`) | `--seq` de 3 corridas + `check-history --weeks 2` en `eventos` (D10 de la tanda 07) y `check-window` en los 4 journeys; el tiempo de la secuencia va a `metrics.extra.json` → `stage_secs_seq` |
| reports | cada PR (dentro de `regression`) | `rebuild-check` de las páginas y `compare-reports` contra el golden y entre las dos corridas de determinismo |
| truth | cada PR (dentro de `regression`) | `ja verify truth` en los 4 journeys; escribe `metrics.extra.json` con la verdad plantada recuperada y los tiempos por etapa |
| benchmark | manual / semanal | tiempos por etapa; se publican en `portfolio-metrics.json` |

Para no versionar parquet grandes, el golden master guarda **hashes por tabla** (esquema + contenido ordenado) y un resumen; las
tablas completas se suben como artefacto del job.
Formato: `harness/golden/<journey>/golden.json` (`ja-golden/1`) con filas, esquema, hash por columna y hash por tabla, y en
`reports` el hash del JSON de cada página resumida y de cada pieza (el HTML no entra). Se reescribe con `just golden-update`.
