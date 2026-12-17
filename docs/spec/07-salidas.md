# 07 · Salidas: tablas, historial y reportes

## 1. Tablas

Formato: parquet en `<output.dir>/tables/<journey_id>/<tabla>.parquet` (o un archivo DuckDB; ver
[09-decisiones.md](09-decisiones.md)). Nombres de columna en inglés y fijos para todos los journeys.

### 1.1 Columnas comunes

| Columna | Significado |
|---|---|
| `journey_id` | El journey |
| `segment`, `segment_value` | `ALL`/`ALL` o el segmento y su valor. Solo en tablas agregadas; las tablas por fila llevan una columna por segmento |
| `goal` | La meta de la fila |
| `state` / `node` | La página |
| `user_id`, `session_id` | Llaves |
| `run_ts` | Momento de la corrida (inyectable para tests) |
| `as_of_date`, `window_start`, `window_days` | Solo en `history/` (D5 de la tanda 07): último día con datos de la corrida, inicio de la ventana y su largo en días |
| `low_confidence` | Poco volumen: se guarda pero no se nombra como hallazgo |

### 1.2 Tablas del contrato (`persist = core`)

| Tabla | Una fila por | Etapa | Historial |
|---|---|---|---|
| `sessions` | sesión | Builder | se reescribe |
| `runs` | paso | Builder | se reescribe |
| `node_ranking` | página (si hay tope) | Builder | se reescribe |
| `eda_data_card` | chequeo | Explore | foto semanal |
| `step_metrics` | página × grupo | Friction | foto semanal |
| `outcome_summary` | grupo | Friction | foto semanal |
| `funnel_summary` | embudo × grupo (si hay embudos) | Friction | foto semanal |
| `intent_validation` | chequeo | Friction | foto semanal |
| `events_scored` | paso | Friction | merge por sesión |
| `session_scores` | sesión | Friction | merge por sesión |
| `path_summary` | ruta × meta × grupo | Paths | foto semanal |
| `attribution` | página × meta × grupo | Paths | foto semanal |
| `path_entropy` | meta × grupo × group | Paths | foto semanal |
| `framework_summary` | vista × categoría × grupo (journeys con marco) | Framework | foto semanal |
| `framework_returns` | grupo (journeys con marco) | Framework | foto semanal |

### 1.3 Tablas de detalle (`persist = full`)

`events`, `eda_base`, `eda_daily`, `eda_state_weekly`, `eda_state_stability`, `eda_session_profile`, `eda_user_profile`,
`eda_navigation_drift`, `eda_findings`, `eda_summary`, `edges`, `loops`, `friction_pairs`, `engagement_by_position`,
`engagement_depth`, `markov_absorption`, `markov_path_states`, `link_gaps`, `page_value`, `segment_coverage`.

Las columnas de cada tabla están en las specs 01, 03, 04, 05 y 06. `segment_coverage`: `stage, analysis, segment,
segment_value, sessions, status (included | skipped), reason`.

## 2. Historial semanal

Va en `<output.dir>/history/<tabla>.parquet`, aparte de `tables/` (D5 de la tanda 07; `ja.harness.history`), con su
tiempo en `run.json` → `timings_secs.history`. `tables/` sigue siendo la foto de la última corrida.

- **Foto semanal:** cada corrida agrega sus filas con `as_of_date`, `window_start` y `window_days`; correr de nuevo una
  fecha de la **misma semana** (lunes a domingo de `as_of_date`, D6) **reemplaza** la foto entera de esa semana. Las
  filas quedan en orden de `as_of_date`. Si una tabla gana columnas, las semanas viejas las llevan nulas.
- **Merge por sesión** (`events_scored`, `session_scores`): sesiones nuevas se agregan, las recientes se re-puntúan, cada sesión
  aparece una sola vez; `as_of_date` = la corrida que la puntuó. Las dos tablas traen las sesiones que empiezan en la
  ventana de la corrida (D7 de la tanda 07): esas reemplazan todas sus filas, por `user_id` + `session_id`; las sesiones
  más viejas conservan las suyas. Llevan también `window_start` y `window_days` de esa corrida.
- **Base:** se sobreescribe.
- Una corrida muestreada o con `output.history = false` no escribe historial.
- **El historial no entra al golden:** una corrida sola deja una foto por tabla y las páginas iguales. Lo prueban
  `--seq`, `ja check-history` y `ja check-window` (spec 08 §3).
- **Lo leen las páginas:** antes de escribirlas, `ja run` lee las fotos de `history/` para "vs the previous week"
  (§4.1). Las tablas por sesión no se leen.
- **Costo:** cada corrida lee y reescribe el archivo entero de cada tabla, así que crece con la historia acumulada
  (0.27 s para los 4 sintéticos con 2 semanas). Partir por semana queda como propuesta (tanda 08).
- **Ventanas que se pisan:** con `window_days` = 90, dos fotos de semanas seguidas comparten 83 días, y casi toda tasa
  sale "about the same". Es el comportamiento acordado (D8); una comparación de solo la última semana queda como
  propuesta (tanda 08).
- Ninguna tabla temporal queda en la salida al terminar: cada archivo se escribe a un temporal (`.<tabla>.parquet.tmp`)
  y se renombra; si algo falla, el temporal se borra y el archivo anterior queda entero.

## 3. Qué muestra cada tipo de journey

| Pieza | Con meta | Engagement | Educativo |
|---|---|---|---|
| Tráfico, calidad, quién visita | ✓ | ✓ | ✓ |
| Profundidad y dónde se atasca | ✓ | ✓ | ✓ |
| Tasa de meta, embudos, intent score | ✓ | – | – |
| Qué páginas hacen seguir (índice de engagement) | en tablas | ✓ | ✓ |
| Tipos de journey, estados, acción siguiente, asistencia | – | – | ✓ |
| Ranking de rutas y crédito | meta y retorno | retorno | retorno |

## 4. Reportes

Por journey y etapa (`explore`, `friction`, `paths`):

1. **Reporte completo** HTML autocontenido (todas las vistas de la etapa).
2. **Página resumida** HTML autocontenida + **su modelo JSON** (`ja-report/1`).

### 4.1 Reglas de la página resumida

- **Una pregunta por página**, escrita arriba (en inglés, fija por etapa):
  - Explore: "Can we trust the data, and who visits?"
  - Friction: "How far do people get, and where do they get stuck?"
  - Paths: "Which routes and pages go hand in hand with success?"
  - Framework (journeys con marco): "Do people move from uncertainty to an informed decision?"
- **Máximo tres elementos primero** (tres tarjetas); lo demás es detalle, en el reporte completo.
- Anatomía, en orden: encabezado (ventana, sesiones, usuarios, dónde empiezan las sesiones, qué significa éxito) → KPIs (máx. 4:
  etiqueta, valor, subtexto con comparación) → "Lo que vemos" (máx. 4 oraciones numeradas + etiqueta "Descriptive only") →
  tarjetas → pie.
- **Vs the previous week** (JA-55, D8 de la tanda 07): si `history/` tiene una foto de una semana lunes–domingo anterior,
  cada KPI suma a su subtexto el valor de la más reciente ("previous week: 7,879"), con su `ref` a `prev.<key>`. Una tasa
  con intervalo dice "up from X the previous week" o "down from X…" solo si los intervalos de las dos semanas no se
  tocan; si se tocan, "about the same as the previous week (X)". Los KPIs de Explore que salen de `eda_summary` (sin
  foto) se comparan con su número de `eda_data_card`. Sin semana anterior (una corrida sola, el golden) o sin foto de
  la métrica, el KPI no cambia. Lo hace `ja.reports.previous`, igual para todas las páginas.
- Un elemento de cada página es el **KPI común**, igual en todos los journeys: Explore = tráfico y tendencia; Friction = el
  resultado (tasa de meta o profundidad); Paths = rutas mejores/peores que el promedio.

| Página | 1 | 2 | 3 |
|---|---|---|---|
| Explore | Tráfico y tendencia (nivel esperado, días inusuales) | Salud de los datos: "Data OK" o "N chequeos a revisar" | Qué miran (páginas que cubren el 80 %) y quién visita (mix de segmentos) |
| Friction | El resultado | Dónde se atasca la gente (lista corta con etiqueta de color) | Qué pasa desde cada página (con meta: cuántos siguen a la meta o terminan el proceso; engagement: a dónde van tras el inicio) |
| Paths | Rutas que funcionan mejor o peor (volumen + etiqueta) | Páginas que ayudan (crédito vs "solo la última página") | Segundo resultado (retorno a 30 días, o por grupo) |

### 4.2 Modelo JSON (`ja-report/1`)

```json
{
  "schema": "ja-report/1",
  "header": { "journey_id": "...", "stage": "friction", "page": "summary | full", "question": "...", "context": ["..."],
              "updated": "YYYY-MM-DD" },
  "kpis": [ { "key": "...", "label": "...", "value": 0.0, "display": "...", "sub": "...", "refs": [ref] } ],
  "see": [ { "text": "...", "metric": "...", "refs": [ref] } ],
  "blocks": [ { "layout": "pair | full", "cards": [ { "key": "...", "title": "...", "subtitle": "...",
                "elements": [ { "type": "chart | bars | pairs | health | table | note | text", "data": {},
                                "refs": [ref] } ] } ] } ],
  "foot": "..."
}
```

`ref` = `{ "key": "<métrica del catálogo>", "where": { "<columna>": valor o [valores] }, "value": ... }`: de dónde sale un
número. En un KPI, `refs[0]` es su valor y las demás, su comparación. Modelo pydantic en `ja.reports.model` (claves
desconocidas = error); `header.updated` = `data_end` de la corrida.

- **Procedencia:** `trace` vuelve a sacar cada `ref` de las tablas de la corrida y exige el mismo valor; además, cada
  número de un KPI o de los `data` de un elemento debe ser el valor de una de sus `refs`.
- Reglas que se validan sin datos: máx. 4 KPIs, 4 oraciones y, en `page = summary`, 3 tarjetas; la pregunta es la fija de
  la etapa; toda `key`/`metric` está en el catálogo y sus `where` usan solo los filtros que el catálogo permite.
- **Números** (`ja.reports.fmt`, una sola función): porcentaje pegado con 1 decimal, 2 bajo 1 % ("3.3%", "0.21%"); miles
  con coma ("7,892"); pasos con 2 decimales; intervalos "95% CI 2.9–3.7%"; nulo = "n/a".
- Cada gráfico lleva los **datos crudos** (series y ejes), no solo la imagen.
- **El HTML se genera desde el JSON**, no al revés: la página debe poder reconstruirse solo con el JSON (lo verifica el harness).
- Cada KPI, oración y tarjeta lleva un `key`/`metric` estable que apunta a una métrica del catálogo, para que la UI y las vistas
  combinadas lo encuentren.
- Estilo visual: el de la página de portafolio, con los tokens en un solo lugar (`ja.reports.style`): modo oscuro de base
  (fondo `#141414`, tinta `#ECE9E3`, tenue `#A3A69C`, superficie `#3B3B46`, acento `#8B88FF`, líneas `#2E2E2C`),
  semánticos de lectura `bad`, `warn`, `mute` (la etiqueta siempre va en texto) y `@media print` en claro. Títulos en
  Newsreader, texto en Inter, datos en JetBrains Mono, **sin descargarlas**: se cae al respaldo del sistema. Texto normal
  ≥ 4.5:1 sobre el fondo; sobre la superficie solo va la tinta (la tenue da 4.47:1). No hay fuentes ni scripts externos:
  todo inline.
- **Render** (`ja.reports.render.render`): encabezado → KPIs → "What we see" (con "Descriptive only") → tarjetas → pie.
  El HTML lleva su JSON en `<script type="application/json" id="ja-report">` (no se ejecuta); `ja rebuild-check <dir>`
  renderiza cada página solo desde ese JSON y exige el mismo HTML byte por byte.
- **`data` por tipo de elemento:**

  | `type` | `data` |
  |---|---|
  | `chart` | `x_name`, `x` (etiquetas), `series`: [{`name`, `values`, `displays`}], `marks` (valores de `x` resaltados). SVG inline con `<title>` y una tabla equivalente oculta para lectores de pantalla |
  | `bars` | `rows`: [{`label`, `value`, `display`, `tag`, `tone`}] |
  | `pairs` | `label`, `names` (las dos columnas), `rows`: [{`label`, `displays`, `tag`, `tone`}] |
  | `health` | `status` (ok · warn · fail), `headline`, `rows`: [{`label`, `status`, `display`}] |
  | `table` | `columns`, `numeric`, `rows` (celdas ya formateadas), `low` (filas `low_confidence`, en tenue) |
  | `note`, `text` | `text` |

  `tone` ∈ {`bad`, `warn`, `mute`, `ok`} elige el color de la etiqueta.

- **Legibilidad** (JA-47a):
  - **Etiquetas:** ningún nombre de columna ni id de chequeo llega a la pantalla. Un solo mapa en `ja.reports.labels`:
    - grupos como "Channel: Direct", "Visit: new" o "Reached the goal: no" (los flags 0/1 como no/yes);
    - los segmentos de la config con su nombre legible;
    - cada chequeo de la data card con su nombre ("Days without data").
  - **Conteos:** enteros ("1", no "1.0"), con plural correcto ("1 day", "2 days").
  - **`pairs`:** un valor con intervalo ("10.0% · 95% CI 8.5–11.7%") muestra el intervalo en una segunda línea chica.
  - **`chart`:** rotula 0 y el máximo del eje vertical, y su leyenda distingue las series por trazo (continuo o
    punteado).
  - **`bars` en tarjetas angostas:**
    - bajo 560 px la barra baja a su propia línea;
    - bajo 380 px el nombre, el número y la barra van uno debajo del otro.

    Nada se encima en anchos ≥ 360 px.

### 4.3 Páginas por etapa

Etapa `reports` de `ja run`, después de Paths, con su tiempo en `run.json` → `timings_secs.reports`. Lee todas las tablas
de la corrida (también las que `persist = core` no guarda) y **no recalcula nada**. Escribe `<out>/reports/<stage>.json`,
`<stage>.html` y `<stage>_full.html`, y borra las páginas viejas.

- **Explore** (`ja.reports.explore`). Encabezado: ventana, sesiones y usuarios, dónde empiezan las sesiones y qué
  significa éxito. KPIs: sesiones de la ventana (por día, días inusuales y faltantes contra el nivel esperado), chequeos a
  revisar (de los que tienen nivel `warn`/`fail`) y páginas que cubren el 80 % de las visitas (de las vistas).
  Tarjetas: (1) sesiones por día contra el nivel esperado, con los días inusuales y faltantes marcados; (2) "Data OK" o
  "N checks to review" con cada chequeo en `warn` o `fail`; (3) las páginas que cubren el 80 % (`overall_session_share`,
  de mayor a menor) y el mix de sesiones por segmento (`segment_coverage` de `step_metrics`, también los `skipped`).
  "What we see": hasta 4 hallazgos de `eda_findings` en su orden de lectura, sin los de `quality` (ya están en la
  tarjeta 2) ni el de `context` (ya está en el encabezado).

- **Friction** (`ja.reports.friction`). KPIs: el resultado (KPI común: con meta, la tasa de meta primaria; sin meta, la
  de sesiones de más de una página; con su Wilson y el rango entre segmentos, de `outcome_summary`) y las páginas con
  posible fricción (con las que la gente vuelve a explorar). Tarjetas: (1) el resultado por grupo; (2) dónde se atasca
  la gente: hasta 6 páginas `friction`, `friction_small` o `navigation` (en ese orden y por `friction_score`), con
  etiqueta en texto y color ("Possible friction" `bad`, "Small cost" `warn`, "Exploring" `mute`) y `friction_score` con
  IC; (3) con meta, `p_goal` de las 6 páginas de contenido más visitadas y cuántos terminan cada embudo; sin meta, a
  dónde van después del inicio (`edges` desde `sessions.start_at`, o desde la página con más entradas). "What we see":
  hasta 2 páginas con costo (cuánto se vuelve contra `base_friction` y el costo en puntos de meta, o en pasos, con IC) y
  los grupos cuyo intervalo queda entero sobre o bajo el de `ALL`.
- **Paths** (`ja.reports.paths`), sobre la meta de la página (D9: la primaria; si no, la primera `return`; sin metas no
  hay página) y en `ALL`. KPI común: "X of N" = rutas `worse` entre las 5 de mayor `volume_rank` que son elegibles,
  contra `base_rate`. Tarjetas: (1) las 8 rutas elegibles más transitadas, con tasa, IC, sesiones y etiqueta
  `better` (`ok`) / `similar` (`mute`) / `worse` (`bad`); (2) hasta 6 páginas de contenido por
  `removal_effect_per_reach`, con `content_share`, `last_touch_content` y `removal_effect` con `re_low`–`re_high` (o
  "no interval" sin bootstrap); (3) el retorno por grupo: `base_rate` de la primera meta `return` en `ALL`,
  `visit_type` y `achieved_primary_goal`. "What we see": hasta 3 rutas `worse` o `better` por volumen, con su IC contra
  el promedio.
- **Framework** (`ja.reports.framework`, JA-51), solo en journeys con marco y en `ALL`. Pregunta (D9 de la tanda 07):
  "Do people move from uncertainty to an informed decision?". Encabezado: ventana, sesiones, inicio y la acción
  siguiente. KPIs: el % de visitas del marco que llega a la acción siguiente (con su Wilson y el rango entre etapas de
  entrada con base suficiente), las visitas del marco y su % del total, y el % que llega más lejos al volver
  (`framework_returns`). Tarjetas: (1) acción siguiente por etapa de entrada, con las etapas de base chica marcadas
  `small` y los cuidados de lectura de spec 06 §5; (2) estados del consumidor y tipos de journey; (3) por modo de
  asistencia: % de visitas, % que llega a la acción siguiente y % que vuelve. "What we see": hasta 4 etapas de entrada
  o modos cuyo IC de llegada queda entero sobre o bajo el de la base (la primera etapa; `content`).
- **Reporte completo** (`ja.reports.full`, `<stage>_full.html`): el mismo `ja-report/1` con `page = full`: la página
  resumida arriba y luego una sección por tabla de la etapa, en este orden: Explore `eda_data_card, eda_findings,
  eda_daily, eda_state_stability, eda_state_weekly, eda_navigation_drift, node_ranking`; Friction `outcome_summary,
  step_metrics, funnel_summary, intent_validation, engagement_depth, engagement_by_position, edges, friction_pairs,
  loops, link_gaps, markov_absorption, markov_path_states`; Paths `path_summary, path_entropy, attribution, page_value`;
  Framework `framework_summary, framework_returns`.
  Sin las tablas por sesión ni por paso (D8). Una tarjeta por grupo: por meta y luego `ALL` primero y cada segmento;
  las filas `low_confidence` van en tenue. Cada grupo muestra hasta 50 filas en el orden de la tabla, con una nota
  cuando hay más (la tabla entera está en `tables/`). Una tabla que la corrida no tiene no aparece. El JSON va solo
  embebido en el HTML. Las celdas usan `fmt(…, "raw")`: el valor guardado con 4 cifras significativas (las tasas, como
  fracción). Tope: < 2 MB por archivo en los sintéticos (test).

- **En el harness** (spec 08 §3 y §6): el golden guarda el hash del JSON de cada página resumida y de cada pieza;
  `ja compare-reports` compara ese contenido sin mirar el estilo y `just regression` corre `rebuild-check` y
  `compare-reports` (golden y determinismo) en los 4 journeys.

### 4.4 Catálogo de métricas (`ja.reports.catalog`)

Cada `key`: tabla, columna, agregación (`value` = la única fila del filtro, `count`, `sum`, `max`, `min`, `list` en el
orden de una columna), filtros permitidos y formato; `→` = una clave dentro de una columna JSON. Una `key` fuera del
catálogo es error.

| `key` | Tabla · columna | Agregación | Filtros | Formato |
|---|---|---|---|---|
| `explore.window_days`, `explore.window_start`, `explore.window_end` | `eda_summary` · `facts_json` → `journey.*` | `value` | – | int / texto |
| `explore.sessions`, `explore.users` | `eda_summary` · `facts_json` → `volume.sessions`, `volume.users` | `value` | – | int |
| `explore.avg_daily_sessions` | `eda_summary` · `facts_json` → `volume.avg_daily_sessions` | `value` | – | num |
| `explore.pages_for_80pct` | `eda_summary` · `facts_json` → `nodes.states_for_80pct_sessions` | `value` | – | int |
| `explore.distinct_pages` | `eda_summary` · `facts_json` → `volume.distinct_states` | `value` | – | int |
| `explore.daily_dates` | `eda_daily` · `date` | `list` por `date` | `is_anomalous`, `is_missing` | texto |
| `explore.daily_sessions` | `eda_daily` · `sessions` | `list` por `date` | – | int |
| `explore.daily_expected` | `eda_daily` · `sessions_expected` | `list` por `date` | – | num |
| `explore.unusual_days` | `eda_daily` · `date` | `count` | `is_anomalous`, `is_missing` | int |
| `explore.checks` | `eda_data_card` · `check` | `count` | `status` | int |
| `explore.check_value` | `eda_data_card` · `value` | `value` | `check` | según `unit` |
| `explore.page_session_share` | `eda_state_stability` · `overall_session_share` | `list` por `state` | `state` | pct |
| `explore.segment_sessions` | `segment_coverage` · `sessions` | `list` por `segment_value` | `analysis`, `segment` | int |
| `explore.finding` | `eda_findings` · `headline` | `value` | `finding_id` | texto |
| `friction.goal_rate`, `friction.goal_ci_low`, `friction.goal_ci_high` | `outcome_summary` · `goal_*` | `value` | grupo | pct |
| `friction.multipage_rate`, `friction.multipage_ci_low`, `friction.multipage_ci_high` | `outcome_summary` · `multipage_*` | `value` | grupo | pct |
| `friction.pages_by_reading` | `step_metrics` · `state` | `count` | grupo, `friction_reading` | int |
| `friction.score`, `friction.ci_low`, `friction.ci_high`, `friction.base` | `step_metrics` · `friction_score`, `friction_ci_*`, `base_friction` | `value` | grupo, `state` | pct |
| `friction.cost_pts`, `friction.cost_pts_ci_low`, `friction.cost_pts_ci_high` | `step_metrics` · `friction_cost_pts*` | `value` | grupo, `state` | num (puntos) |
| `friction.cost_steps`, `friction.cost_steps_ci_low`, `friction.cost_steps_ci_high` | `step_metrics` · `friction_cost_steps*` | `value` | grupo, `state` | pasos |
| `friction.p_goal` | `step_metrics` · `p_goal` | `value` | grupo, `state` | pct |
| `friction.funnel_completed`, `friction.funnel_started` | `funnel_summary` · `completed_rate`, `sessions_entry` | `value` | grupo, `funnel` | pct / int |
| `friction.edge_prob` | `edges` · `prob` | `value` | grupo, `src`, `dst` | pct |

| `paths.routes` | `path_summary` · `path_key` | `count` | grupo, `goal`, `volume_rank`, `eligible`, `efficiency_tier` | int |
| `paths.base_rate` | `path_summary` · `base_rate` | `max` (es igual en todo el grupo) | grupo, `goal` | pct |
| `paths.route_rate`, `paths.route_ci_low`, `paths.route_ci_high`, `paths.route_sessions` | `path_summary` · `goal_rate`, `ci_*`, `sessions` | `value` | grupo, `goal`, `path_key` | pct / int |
| `paths.content_share`, `paths.last_touch_content`, `paths.removal_effect`, `paths.re_low`, `paths.re_high` | `attribution` · misma columna | `value` | grupo, `goal`, `state` | pct |
| `paths.per_reach` | `attribution` · `removal_effect_per_reach` | `value` | grupo, `goal`, `state` | pasos (×) |
| `framework.share`, `framework.ci_low`, `framework.ci_high`, `framework.sessions`, `framework.base` | `framework_summary` · `share`, `ci_*`, `sessions`, `base_sessions` | `value` | grupo, `view`, `category` | pct / int |
| `framework.returns_share`, `framework.returns_ci_low`, `framework.returns_ci_high`, `framework.returns_users` | `framework_returns` · `share`, `ci_*`, `users` | `value` | grupo | pct / int |
| `prev.<key>` | la misma métrica que `<key>`, leída de `history/<tabla>` (solo tablas "foto semanal") | la de `<key>` | los de `<key>` + `as_of_date` (ISO) | el de `<key>` |
| `full.<tabla>` | cada tabla del reporte completo · `journey_id` | `count` (filas) | `goal`, grupo | int |

"grupo" = `segment`, `segment_value`.
