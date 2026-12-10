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
| `as_of_date`, `window_start`, `window_days` | Historial: último día de datos de la corrida, inicio de la ventana y largo |
| `low_confidence` | Poco volumen: se guarda pero no se nombra como hallazgo |

### 1.2 Tablas del contrato (`persist = core`)

| Tabla | Una fila por | Etapa | Historial |
|---|---|---|---|
| `sessions` | sesión | Builder | se reescribe |
| `runs` | paso | Builder | se reescribe |
| `node_ranking` | página (si hay tope) | Builder | se reescribe |
| `eda_data_card` | chequeo | Explore | foto semanal |
| `step_metrics` | página × grupo | Friction | foto semanal |
| `funnel_summary` | embudo × grupo (si hay embudos) | Friction | foto semanal |
| `intent_validation` | chequeo | Friction | foto semanal |
| `events_scored` | paso | Friction | merge por sesión |
| `session_scores` | sesión | Friction | merge por sesión |
| `path_summary` | ruta × meta × grupo | Paths | foto semanal |
| `attribution` | página × meta × grupo | Paths | foto semanal |
| `path_entropy` | meta × grupo × group | Paths | foto semanal |

### 1.3 Tablas de detalle (`persist = full`)

`events`, `eda_base`, `eda_daily`, `eda_state_weekly`, `eda_state_stability`, `eda_session_profile`, `eda_user_profile`,
`eda_navigation_drift`, `eda_findings`, `eda_summary`, `edges`, `loops`, `friction_pairs`, `engagement_by_position`,
`engagement_depth`, `markov_absorption`, `markov_path_states`, `link_gaps`, `page_value`, `segment_coverage`.

Las columnas de cada tabla están en las specs 01, 03, 04, 05 y 06. `segment_coverage`: `stage, analysis, segment,
segment_value, sessions, status (included | skipped), reason`.

## 2. Historial semanal

- **Foto semanal:** cada corrida agrega sus filas con `as_of_date`; correr de nuevo la misma semana **reemplaza** su foto.
- **Merge por sesión** (`events_scored`, `session_scores`): sesiones nuevas se agregan, las recientes se re-puntúan, cada sesión
  aparece una sola vez; `as_of_date` = la corrida que la puntuó.
- **Base:** se sobreescribe.
- Una corrida muestreada o con `output.history = false` no escribe historial.
- Ninguna tabla temporal queda en la salida al terminar.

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

- **Una pregunta por página**, escrita arriba:
  - Explore: "¿Podemos confiar en los datos y quién visita?"
  - Friction: "¿Hasta dónde llega la gente y dónde se atasca?"
  - Paths: "¿Qué rutas y páginas van de la mano con el éxito?"
- **Máximo tres elementos primero**; lo demás es detalle.
- Anatomía, en orden: encabezado (ventana, sesiones, usuarios, dónde empiezan las sesiones, qué significa éxito) → KPIs (máx. 4:
  etiqueta, valor, subtexto con comparación) → "Lo que vemos" (máx. 4 oraciones numeradas + etiqueta "Descriptive only") →
  tarjetas → pie.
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
  "header": { "journey_id": "...", "stage": "friction", "question": "...", "context": ["..."], "updated": "YYYY-MM-DD" },
  "kpis": [ { "key": "...", "label": "...", "value": 0.0, "display": "...", "sub": "..." } ],
  "see": [ { "text": "...", "metric": "..." } ],
  "blocks": [ { "layout": "pair | full", "cards": [ { "key": "...", "title": "...", "subtitle": "...",
                "elements": [ { "type": "chart | bars | pairs | health | table | note | text", "data": {} } ] } ] } ],
  "foot": "..."
}
```

- Cada gráfico lleva los **datos crudos** (series y ejes), no solo la imagen.
- **El HTML se genera desde el JSON**, no al revés: la página debe poder reconstruirse solo con el JSON (lo verifica el harness).
- Cada KPI, oración y tarjeta lleva un `key`/`metric` estable que apunta a una métrica del catálogo, para que la UI y las vistas
  combinadas lo encuentren.
- Estilo visual: el de la página de portafolio (tokens de color y tipografía en un solo lugar). No hay fuentes ni scripts
  externos: todo inline.
