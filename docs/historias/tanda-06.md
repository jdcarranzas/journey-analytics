# Tanda 06 · Reportes: modelo JSON, páginas resumidas y reportes completos

**Objetivo de la tanda:** al cerrarla, `uv run ja run configs/<journey>.json` escribe, para cada etapa (`explore`,
`friction`, `paths`) de los 4 journeys sintéticos:

- una **página resumida** HTML autocontenida y su **modelo JSON** (`ja-report/1`);
- un **reporte completo** HTML autocontenido con todas las vistas de la etapa.

El HTML se genera **solo desde el JSON**, y el harness lo comprueba: `ja rebuild-check` reconstruye cada página desde su
JSON y `ja compare-reports` compara el contenido de dos corridas sin mirar el estilo.

Orden obligatorio: JA-40a → JA-41 → JA-42 → JA-43 → JA-44 → JA-45 → JA-46 → JA-47.

Reglas que valen para toda la tanda (las de las tandas anteriores siguen):

- **Etapa `reports`** en `ja run`, después de Paths, con tiempo propio en `run.json` → `timings_secs`. Lee las tablas ya
  calculadas; **no recalcula nada**. Si un número no está en una tabla, primero va a la tabla, en la historia de su etapa,
  y después al reporte.
- **Salida:** `<out>/reports/<stage>.json`, `<stage>.html` y `<stage>_full.html` (D8).
- **Textos al lector en inglés**, con un solo formato de números (D5) y la etiqueta "Descriptive only". Ninguna oración usa
  lenguaje causal (test, como en el brief de Explore).
- **Cada número de una página resumida sale de una tabla de la corrida** y tiene `key`/`metric` del catálogo (D1). Un test
  recorre el JSON y exige que cada valor se pueda rastrear a su tabla y columna.
- **Cada número viene con una comparación y cada tasa con su intervalo** (principios 2 y 3 de la spec 00), usando solo lo
  que ya hay en las tablas (D6).
- **Golden:** las tablas no cambian. El golden suma el JSON de cada página resumida (D4); el HTML no entra en el golden.
- **Sin dependencias nuevas** salvo que se proponga y se acepte: HTML con la librería estándar y gráficos SVG inline (D3).
- **Fuera de alcance:** historial semanal y "vs la semana anterior" (tanda 07), marco de etapas y su página (tanda 07),
  vistas combinadas y `output.report_parts` (spec 06 §6, fase posterior).

---

## JA-40a · Cierre de Paths: "Other" fuera del contenido, fricción de ruta sin variación y textos de la verdad plantada

**Como** analista, **quiero** que el crédito y la fricción de rutas no muestren resultados que no se pueden accionar o que no
dicen nada, **para** que las páginas resumidas de esta tanda partan de tablas limpias.

**Criterios de aceptación**
- [ ] `is_content` excluye `nodes.other_label` y `_MISSING` en `attribution` y `page_value`: son cubetas, no páginas que alguien
      pueda mejorar. Spec 05 §2 y §3 lo dicen.
- [ ] `friction` de rutas queda nulo, además de con menos de 3 elegibles (D5 de la tanda 05), cuando `loops_per_session` no
      varía entre las rutas elegibles (p. ej. todas en 0); el PR muestra cuántas filas pasan de `Low` a nulo por journey.
- [ ] El texto `expect` de `goal_booster` y `worse_route` en `_truth.json` dice lo que se verifica (D1 y D7 de la tanda 05);
      los parquet conservan su hash.
- [ ] Golden actualizado solo en `attribution`, `page_value` y `path_summary`; la verdad plantada sigue 86/86.

**Spec:** 05 §1.1, §2, §3. **Depende de:** tanda 05.

---

## JA-41 · Modelo `ja-report/1` y catálogo de métricas

**Como** desarrollador, **quiero** un modelo tipado del JSON de reporte y un catálogo de métricas, **para** que cada número
de una página diga de dónde sale y la UI lo encuentre por una llave estable.

**Criterios de aceptación**
- [ ] Paquete `ja.reports`. Modelo pydantic de `ja-report/1` (spec 07 §4.2): `header`, `kpis` (máx. 4), `see` (máx. 4
      oraciones), `blocks` → `cards` → `elements` con `type` ∈ {chart, bars, pairs, health, table, note, text}.
      Claves desconocidas = error, como en la config.
- [ ] Catálogo `ja.reports.catalog` según D1: cada `key` apunta a tabla, columna, filtro (meta, grupo) y formato. Un KPI,
      oración o tarjeta con una `key` que no está en el catálogo es error.
- [ ] Reglas de la página resumida que se pueden validar sin datos (spec 07 §4.1): máximo 4 KPIs, 4 oraciones, 3
      elementos primero; `question` fija por etapa.
- [ ] Formato de números según D5, en una sola función (`ja.reports.fmt`), con tests a mano.
- [ ] Test: un JSON de ejemplo escrito a mano valida; uno con una `key` fuera del catálogo o 5 KPIs falla con un mensaje
      que dice qué campo.

**Spec:** 07 §4.1, §4.2. **Depende de:** JA-40a.

---

## JA-42 · Del JSON al HTML y `ja rebuild-check`

**Como** lector, **quiero** una página autocontenida que se abra sin internet, **para** compartirla como un archivo.

**Criterios de aceptación**
- [ ] `render(report) -> str`: HTML autocontenido, sin fuentes ni scripts externos, con los tokens de estilo en un solo
      lugar (`ja.reports.style`, D2). Anatomía de spec 07 §4.1: encabezado → KPIs → "What we see" → tarjetas → pie.
- [ ] Gráficos en SVG inline (D3), con `<title>` y los datos crudos de la serie en el JSON. Cada gráfico tiene una tabla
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
- [ ] "What we see": hasta 4 oraciones tomadas de `eda_findings`, en su orden de lectura (D7).
- [ ] En los 4 journeys: la página valida contra el modelo, pasa `rebuild-check` y cada número se rastrea a su tabla.

**Spec:** 07 §4.1, 03 §7. **Depende de:** JA-42.

---

## JA-44 · Página resumida de Friction

**Como** analista, **quiero** ver hasta dónde llega la gente y dónde se atasca, **para** saber qué páginas mirar primero.

**Criterios de aceptación**
- [ ] Pregunta: "How far do people get, and where do they get stuck?".
- [ ] KPI común "el resultado": con meta, la tasa de meta con su Wilson; sin meta, la profundidad (`engagement_depth`),
      comparada según D6.
- [ ] Tarjeta 2: dónde se atasca la gente, una lista corta desde `step_metrics.friction_reading` con una etiqueta de color
      por lectura (D10).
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
      principal de la página (D9).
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
- [ ] `<stage>_full.html` por etapa: la página resumida arriba y luego una sección por tabla de la etapa, según D8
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
- [ ] El golden guarda un hash del JSON de cada página resumida (D4). `ja compare --skip-reports` los omite.
- [ ] `just regression` corre `rebuild-check` y `compare-reports` (golden y determinismo) en los 4 journeys; un cambio de
      solo estilo deja todo `ALL IDENTICAL`.
- [ ] Tests que cambian un número o una oración del JSON y exigen que `compare-reports` lo detecte.
- [ ] `harness/README.md`, spec 07 §4 y 08 §3 y §6 lo dicen.

**Spec:** 07 §4, 08 §3, §6. **Depende de:** JA-46.

---

## Decisiones de la revisión (2026-12-15)

- **D1 · Catálogo.** Se acepta `ja.reports.catalog` + tabla en spec 07 §4.3; una `key` fuera del catálogo es error.
- **D2 · Estilo.** Los tokens del portafolio no son de terceros: son del propio autor y se pueden usar. Van en `ja.reports.style`:
  - Modo oscuro (base): fondo `#141414`, tinta `#ECE9E3`, tenue `#A3A69C`, superficie `#3B3B46`, acento `#8B88FF`,
    líneas `#2E2E2C`.
  - Tipografía: títulos `Newsreader, Georgia, serif`; texto `Inter, system-ui, sans-serif`; datos y etiquetas
    `"JetBrains Mono", ui-monospace, monospace`. **Sin descargar fuentes**: se nombran y se cae al respaldo del sistema.
  - `@media print` en claro (fondo blanco, tinta `#141414`), para imprimir y exportar.
  - Test de contraste: texto normal ≥ 4.5:1 y texto grande ≥ 3:1 sobre fondo y superficie.
- **D3 · Gráficos.** Se acepta SVG inline sin JavaScript.
- **D4 · Golden.** Se acepta: el JSON con su hash entra al golden; el HTML no. `header.updated` = `data_end`.
- **D5 · Números.** Cambia la propuesta: el lector es angloparlante, así que el porcentaje va **pegado** ("3.3%", "0.21%",
  "95% CI 2.9–3.7%"). El resto como se propuso: 1 decimal (2 si < 1%), miles con coma ("7,892"), pasos con 2 decimales. Una
  sola función.
- **D6 · Comparaciones.** Se acepta: solo las que ya están en las tablas; "vs el periodo anterior" llega en la tanda 07.
- **D7 · "What we see".** Se acepta: por reglas, sin texto libre ni IA; solo oraciones con intervalo y comparación.
- **D8 · Salida.** Se acepta: `ja run` siempre escribe `<out>/reports/`; el reporte completo excluye las tablas por sesión y por paso.
- **D9 · Meta de Paths.** Se acepta: la primaria si existe; si no, la primera `return`.
- **D10 · Colores de lectura.** Se acepta el esquema, con tokens semánticos propios para el fondo oscuro (`bad`, `warn`, `mute`)
  que pasen el test de contraste de D2. La etiqueta siempre va en texto.
- **Pendientes de la tanda 05:** los tres entran en JA-40a.

## Al cerrar la tanda

- Resumen en el PR de JA-47: las 12 páginas resumidas (4 journeys × 3 etapas), qué se rastrea a qué tabla y tamaño y
  tiempo de los reportes.
- Proponer la tanda 07 (marco de etapas e historial semanal, spec 06 y 07 §2).
