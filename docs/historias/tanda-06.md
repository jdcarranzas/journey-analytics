# Tanda 06 · Reportes: modelo JSON, páginas resumidas y reportes completos

**Objetivo de la tanda:** al cerrarla, `uv run ja run configs/<journey>.json` escribe, para cada etapa (`explore`,
`friction`, `paths`) de los 4 journeys sintéticos:

- una **página resumida** HTML autocontenida y su **modelo JSON** (`ja-report/1`);
- un **reporte completo** HTML autocontenido con todas las vistas de la etapa.

El HTML se genera **solo desde el JSON**, y el harness lo comprueba: `ja rebuild-check` reconstruye cada página desde su
JSON y `ja compare-reports` compara el contenido de dos corridas sin mirar el estilo.

Orden obligatorio: JA-41 → JA-42 → JA-43 → JA-44 → JA-45 → JA-46 → JA-47.

Reglas que valen para toda la tanda (las de las tandas anteriores siguen):

- **Etapa `reports`** en `ja run`, después de Paths, con tiempo propio en `run.json` → `timings_secs`. Lee las tablas ya
  calculadas; **no recalcula nada**. Si un número no está en una tabla, primero va a la tabla, en la historia de su etapa,
  y después al reporte.
- **Salida:** `<out>/reports/<stage>.json`, `<stage>.html` y `<stage>_full.html` (P8).
- **Textos al lector en inglés**, con un solo formato de números (P5) y la etiqueta "Descriptive only". Ninguna oración usa
  lenguaje causal (test, como en el brief de Explore).
- **Cada número de una página resumida sale de una tabla de la corrida** y tiene `key`/`metric` del catálogo (P1). Un test
  recorre el JSON y exige que cada valor se pueda rastrear a su tabla y columna.
- **Cada número viene con una comparación y cada tasa con su intervalo** (principios 2 y 3 de la spec 00), usando solo lo
  que ya hay en las tablas (P6).
- **Golden:** las tablas no cambian. El golden suma el JSON de cada página resumida (P4); el HTML no entra en el golden.
- **Sin dependencias nuevas** salvo que se proponga y se acepte: HTML con la librería estándar y gráficos SVG inline (P3).
- **Fuera de alcance:** historial semanal y "vs la semana anterior" (tanda 07), marco de etapas y su página (tanda 07),
  vistas combinadas y `output.report_parts` (spec 06 §6, fase posterior).

---

## JA-41 · Modelo `ja-report/1` y catálogo de métricas

**Como** desarrollador, **quiero** un modelo tipado del JSON de reporte y un catálogo de métricas, **para** que cada número
de una página diga de dónde sale y la UI lo encuentre por una llave estable.

**Criterios de aceptación**
- [ ] Paquete `ja.reports`. Modelo pydantic de `ja-report/1` (spec 07 §4.2): `header`, `kpis` (máx. 4), `see` (máx. 4
      oraciones), `blocks` → `cards` → `elements` con `type` ∈ {chart, bars, pairs, health, table, note, text}.
      Claves desconocidas = error, como en la config.
- [ ] Catálogo `ja.reports.catalog` según P1: cada `key` apunta a tabla, columna, filtro (meta, grupo) y formato. Un KPI,
      oración o tarjeta con una `key` que no está en el catálogo es error.
- [ ] Reglas de la página resumida que se pueden validar sin datos (spec 07 §4.1): máximo 4 KPIs, 4 oraciones, 3
      elementos primero; `question` fija por etapa.
- [ ] Formato de números según P5, en una sola función (`ja.reports.fmt`), con tests a mano.
- [ ] Test: un JSON de ejemplo escrito a mano valida; uno con una `key` fuera del catálogo o 5 KPIs falla con un mensaje
      que dice qué campo.

**Spec:** 07 §4.1, §4.2. **Depende de:** tanda 05.

---

## JA-42 · Del JSON al HTML y `ja rebuild-check`

**Como** lector, **quiero** una página autocontenida que se abra sin internet, **para** compartirla como un archivo.

**Criterios de aceptación**
- [ ] `render(report) -> str`: HTML autocontenido, sin fuentes ni scripts externos, con los tokens de estilo en un solo
      lugar (`ja.reports.style`, P2). Anatomía de spec 07 §4.1: encabezado → KPIs → "What we see" → tarjetas → pie.
- [ ] Gráficos en SVG inline (P3), con `<title>` y los datos crudos de la serie en el JSON. Cada gráfico tiene una tabla
      equivalente para lectores de pantalla.
- [ ] El HTML lleva su JSON embebido (`<script type="application/json">`, que no se ejecuta). `ja rebuild-check <dir>`
      vuelve a renderizar cada página **solo desde ese JSON** y exige el mismo HTML byte por byte.
- [ ] Test: renderizar el JSON de ejemplo de JA-41 da un HTML que contiene cada texto y cada valor formateado del JSON;
      cambiar un valor del JSON embebido hace fallar `rebuild-check`.

**Spec:** 07 §4, 08 §3. **Depende de:** JA-41.

---

## JA-43 · Página resumida de Explore

**Como** analista, **quiero** saber en una página si puedo confiar en los datos y quién visita, **para** decidir si sigo
con el análisis.

**Criterios de aceptación**
- [ ] Pregunta: "Can we trust the data, and who visits?". Encabezado con ventana, sesiones, usuarios, dónde empiezan las
      sesiones y qué significa éxito (spec 07 §4.1).
- [ ] KPI común: tráfico y tendencia, con el nivel esperado y los días inusuales de `eda_daily` como comparación.
- [ ] Tarjeta 2: "Data OK" o "N checks to review", desde `eda_data_card` (`warn` y `fail`).
- [ ] Tarjeta 3: páginas que cubren el 80 % de las visitas y el mix de segmentos.
- [ ] "What we see": hasta 4 oraciones tomadas de `eda_findings`, en su orden de lectura (P7).
- [ ] En los 4 journeys: la página valida contra el modelo, pasa `rebuild-check` y cada número se rastrea a su tabla.

**Spec:** 07 §4.1, 03 §7. **Depende de:** JA-42.

---

## JA-44 · Página resumida de Friction

**Como** analista, **quiero** ver hasta dónde llega la gente y dónde se atasca, **para** saber qué páginas mirar primero.

**Criterios de aceptación**
- [ ] Pregunta: "How far do people get, and where do they get stuck?".
- [ ] KPI común "el resultado": con meta, la tasa de meta con su Wilson; sin meta, la profundidad (`engagement_depth`),
      comparada según P6.
- [ ] Tarjeta 2: dónde se atasca la gente, una lista corta desde `step_metrics.friction_reading` con una etiqueta de color
      por lectura (P10).
- [ ] Tarjeta 3: qué pasa desde cada página. Con meta: cuántos siguen a la meta o terminan el proceso (`funnel_summary`,
      `p_goal`). Sin meta: a dónde van después del inicio (`edges`).
- [ ] En los 4 journeys: la página valida, pasa `rebuild-check` y cada número se rastrea a su tabla. En eventos la tarjeta
      2 nombra a Comparador como posible fricción y a Galería como exploración (verdad plantada).

**Spec:** 07 §4.1, 04. **Depende de:** JA-43.

---

## JA-45 · Página resumida de Paths

**Como** analista, **quiero** ver qué rutas y páginas van de la mano con el éxito, **para** saber qué probar.

**Criterios de aceptación**
- [ ] Pregunta: "Which routes and pages go hand in hand with success?".
- [ ] KPI común: "X of the 5 most used routes perform worse than average" (`volume_rank`, `efficiency_tier`), de la meta
      principal de la página (P9).
- [ ] Tarjeta 1: rutas que rinden mejor o peor, con volumen y etiqueta (`better` / `similar` / `worse`), solo elegibles.
- [ ] Tarjeta 2: páginas que ayudan, con el crédito de contenido junto a "solo la última página" (`last_touch_content`) y el
      crédito por alcance (`removal_effect_per_reach`, D1 de la tanda 05), con `re_low`–`re_high` donde hay bootstrap.
- [ ] Tarjeta 3: segundo resultado, el retorno a 30 días por grupo (`base_rate` de la meta `return` en `path_summary`
      con `visit_type` y `achieved_primary_goal`, D8 de la tanda 05).
- [ ] En los 4 journeys: la página valida, pasa `rebuild-check` y cada número se rastrea a su tabla. En eventos, la ruta
      plantada aparece como `worse` y Guía de requisitos encabeza el crédito por alcance.

**Spec:** 07 §4.1, 05. **Depende de:** JA-44.

---

## JA-46 · Reportes completos

**Como** analista, **quiero** todas las vistas de una etapa en un archivo, **para** ir más allá de las tres tarjetas.

**Criterios de aceptación**
- [ ] `<stage>_full.html` por etapa: la página resumida arriba y luego una sección por tabla de la etapa, según P8
      (`ALL` primero, luego cada segmento, con las filas `low_confidence` marcadas).
- [ ] Mismo renderer y mismos tokens que la resumida; también se genera desde un JSON (`ja-report/1` con más bloques).
- [ ] Un journey sin meta no muestra secciones vacías: si una tabla no existe (p. ej. `funnel_summary`), su sección no
      aparece.
- [ ] Tamaño: cada reporte completo de los sintéticos pesa menos de 2 MB (tope en el test).

**Spec:** 07 §4. **Depende de:** JA-45.

---

## JA-47 · Reportes en el harness

**Como** desarrollador, **quiero** que la regresión cubra los reportes, **para** cambiar el estilo sin miedo y no cambiar
un número sin querer.

**Criterios de aceptación**
- [ ] `ja compare-reports a b`: compara el **contenido** de las páginas resumidas (KPIs, oraciones, tarjetas, datos de
      gráficos), sin importar el estilo, con el mismo formato de salida que `ja compare`.
- [ ] El golden guarda un hash del JSON de cada página resumida (P4). `ja compare --skip-reports` los omite.
- [ ] `just regression` corre `rebuild-check` y `compare-reports` (golden y determinismo) en los 4 journeys; un cambio de
      solo estilo deja todo `ALL IDENTICAL`.
- [ ] Tests que cambian un número o una oración del JSON y exigen que `compare-reports` lo detecte.
- [ ] `harness/README.md`, spec 07 §4 y 08 §3 y §6 lo dicen.

**Spec:** 07 §4, 08 §3, §6. **Depende de:** JA-46.

---

## Preguntas para la revisión

- **P1 · Catálogo de métricas.** Spec 07 §4.2 pide que cada KPI, oración y tarjeta apunte a "una métrica del catálogo", pero
  ninguna spec define ese catálogo. **Propuesta:** un módulo `ja.reports.catalog` y una tabla en spec 07 §4.3. Cada entrada
  lleva `key` (p. ej. `paths.worse_in_top5`), etapa, tabla, columna, filtro (meta, grupo), formato y una descripción de una
  línea en inglés. Crece con cada página; una `key` fuera del catálogo es error.
- **P2 · Estilo visual.** Spec 07 dice "el de la página de portafolio", pero sus tokens viven en otro repo y la regla de
  clean-room no me deja leerlo. **Propuesta:** tokens propios y sobrios en `ja.reports.style` (paleta corta, una familia de
  sistema, escala de espacios), en un solo lugar. Si me pasas los valores de los tokens del portafolio en la revisión, los
  uso tal cual.
- **P3 · Gráficos.** **Propuesta:** SVG inline generado en Python, sin JavaScript ni librerías: barras, línea de tráfico con
  banda del nivel esperado y barras con intervalo. Así `rebuild-check` es determinista, el archivo se abre sin internet y no
  hay dependencias nuevas. Interactividad (filtros por segmento), ninguna en esta tanda.
- **P4 · Qué entra en el golden.** **Propuesta:** el JSON de cada página resumida, con su hash, pero no el HTML, para que
  cambiar el estilo no rompa la regresión. `header.updated` = último día de datos (`data_end`), nunca el reloj.
- **P5 · Formato de números.** **Propuesta:** porcentajes con 1 decimal ("3.3 %"); tasas chicas (< 1 %) con 2 ("0.21 %");
  conteos con separador de miles ("7,892"); pasos con 2 decimales; intervalos como "3.3 % (95 % CI 2.9–3.7 %)". Una sola
  función, también para las oraciones.
- **P6 · Comparaciones sin historial.** El principio 2 pide una comparación para cada número, y "vs la semana anterior"
  necesita el historial (tanda 07). **Propuesta:** usar solo comparaciones que ya están en las tablas:
  - Explore: el nivel esperado (`eda_daily`);
  - Friction: la tasa de meta contra la de los segmentos, y la profundidad contra la mediana de páginas;
  - Paths: cada ruta contra `base_rate`.

  Ningún cálculo nuevo; "vs el periodo anterior" se agrega en la tanda 07.
- **P7 · "What we see".** **Propuesta:** oraciones por reglas, como `eda_findings`.
  - Explore toma las primeras 4 de `eda_findings`.
  - Friction y Paths tienen reglas propias en `ja.reports`, cada una con su `metric`.
  - Solo entran oraciones cuyo número tiene intervalo y comparación.
  - Sin texto libre ni IA.
- **P8 · Salida y reporte completo.** **Propuesta:** `ja run` escribe siempre los reportes en `<out>/reports/`. No es una
  opción nueva: la spec ya lo pide (08 §3).
  - "Todas las vistas" = una sección por tabla de la etapa, con las columnas de la spec y hasta 50 filas por grupo,
    ordenadas por la llave de lectura de cada tabla.
  - Las tablas por sesión o por paso (`events_scored`, `session_scores`, `sessions`, `runs`) no entran: no son vistas.
- **P9 · Meta de la página de Paths.** **Propuesta:** la meta primaria si existe; si no, la primera `return` de la config. Las
  demás metas van al reporte completo.
- **P10 · Colores de lectura.** **Propuesta:**
  - `friction`: rojo, "Possible friction";
  - `friction_small`: ámbar;
  - `navigation`: gris, "Exploring";
  - el resto, sin color.

  Las etiquetas también van en texto: el color nunca es la única señal.

## Pendientes de la tanda 05 (no entran en esta tanda salvo que se decida)

- `friction` de las rutas sale `Low` en todas: las rutas elegibles de los sintéticos no tienen vueltas (#47).
- "Other (outside top 30)" cuenta como contenido en `attribution` y `page_value` (#52).
- El texto `expect` de `_truth.json` para `goal_booster` y `worse_route` no dice lo de D1 y D7 (#52).

## Al cerrar la tanda

- Resumen en el PR de JA-47: las 12 páginas resumidas (4 journeys × 3 etapas), qué se rastrea a qué tabla y tamaño y
  tiempo de los reportes.
- Proponer la tanda 07 (marco de etapas e historial semanal, spec 06 y 07 §2).
