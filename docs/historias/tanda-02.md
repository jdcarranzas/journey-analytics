# Tanda 02 · Explore: volumen, chequeos, estabilidad, deriva y hallazgos

**Objetivo de la tanda:** al cerrarla, `uv run ja run configs/<journey>.json` produce las tablas de Explore de
`docs/spec/03-explore.md` para los 4 journeys sintéticos, y Explore **recupera la verdad plantada que le toca**: los conteos de
calidad de `_truth.json`, el día faltante (2026-05-12), el día con pico (2026-06-17) y la semana de deriva (2026-06-29, con
su página de origen) en los 4 journeys, sin falsos positivos de deriva en las demás semanas.

Orden obligatorio: JA-10 → JA-11 → JA-12 → JA-13 → JA-14 → JA-15 → JA-16.

Reglas que valen para toda la tanda:
- Cada historia agrega tablas a la salida: el golden cambia **solo** por las tablas nuevas (las del Builder siguen `ALL
  IDENTICAL`) y el PR corre `just golden-update` y lo explica.
- Umbrales `warn` / `fail` de la data card como constantes de `ja.explore` con los valores de spec 03 §2 (ver P3).
- Todo texto de hallazgos se redacta como asociación, nunca como causa.
- Textos que ve el lector (`headline`, `brief_markdown`, etiquetas) en **inglés**; mensajes de la CLI en español (ver D5).

---

## JA-10 · Base de Explore y volumen diario (`eda_base`, `eda_daily`)

**Como** analista, **quiero** ver el tráfico diario contra lo esperado, **para** saber qué días faltan o son inusuales antes de
leer cualquier otro número.

**Criterios de aceptación**
- [x] Paquete `ja.explore` y etapa `explore` en `ja run` (después del Builder; tiempo propio en `run.json` → `timings_secs`).
- [x] `eda_base`: los hits **limpios** de la ventana con las columnas de `events` + `date`, `week` (lunes), `hour` (D1).
- [x] `eda_daily` con las columnas de spec 03 §1; un día sin datos dentro de la ventana aparece con 0 y `is_missing = true`.
- [x] Nivel esperado: mediana de los mismos días de la semana en ±4 semanas, escalada por la mediana móvil de 7 días; z robusto
      con `ja.stats.robust_z`; `is_anomalous` si |z| > 3.5. Casos de borde documentados (pocas semanas, MAD = 0).
- [x] Test con una serie chica escrita a mano (nivel, z, faltante, MAD = 0).
- [x] Verdad plantada, en los 4 journeys: 2026-05-12 `is_missing`; 2026-06-17 `is_anomalous` con `sessions_z` > 3.5.

**Spec:** 03 §1, 01 §6, 07 §1.3. **Depende de:** JA-09.
**Fuera de alcance:** data card (JA-11), gráficos.

---

## JA-11 · Data card I: chequeos de fuente y de calidad

**Como** analista, **quiero** una tarjeta con el estado de cada chequeo de datos, **para** decidir de un vistazo si puedo confiar
en la fuente.

**Criterios de aceptación**
- [x] `eda_data_card` con las columnas de spec 03 §2 y estados `ok` / `warn` / `fail` / `info`.
- [x] Chequeos de fuente y calidad: nulos (usuario, sesión, tiempo, segmentos, página), timestamps ilegibles y futuros, `dwell`
      negativo / nulo / > 1 día, espacios, variantes de mayúsculas, duplicados, mismo nodo en el mismo segundo, `event_id` en
      varias sesiones, sesión con varios usuarios, sesiones > 24 h, placeholders.
- [x] Tamaño y tiempo: `rows`, `users`, `sessions`, `distinct_states`, `top5_states_hit_share_pct`, `peak_hour_of_day`,
      `rows_kept_in_base_pct`, `window_days`, `complete_weeks`, `missing_days`, `anomalous_days`, `avg_daily_sessions`,
      `daily_sessions_cv`.
- [x] Efecto del tope de nodos (`nodes_kept_by_cap`, `other_label_hits_pct`, `sessions_touching_other_label_pct`,
      `steps_merged_by_cap_pct`): en `articulos`, `info`; sin tope, la fila dice `n/a` en `note`.
- [x] Denominadores según D2, escritos en `note`.
- [x] Umbrales en `ja.explore.thresholds` (D3) y test que los compara con la tabla de spec 03 §2.
- [x] Conteo observable de `same_second_same_state_rows` agregado al generador (D4); test: los parquet sintéticos conservan su hash.
- [x] Test por umbral: un valor justo debajo y justo encima de `warn` y de `fail`.
- [x] Verdad plantada: cada conteo de `_truth.json` se reproduce como valor de su chequeo (mismas cantidades que el verificador
      de JA-08) en los 4 journeys.

**Spec:** 03 §2, 01 §1–§3, §6. **Depende de:** JA-10.
**Fuera de alcance:** chequeos de estabilidad y deriva (JA-13, JA-14).

---

## JA-12 · Sesiones y usuarios (`eda_session_profile`, `eda_user_profile`)

**Como** analista, **quiero** perfiles de sesión y de usuario, **para** saber cuánto navega la gente y cuántos logran la meta.

**Criterios de aceptación**
- [x] `eda_session_profile` (una fila por sesión de la ventana) con `achieved_goal` / `attempted_goal` / no logró y
      `hits_pre_funnel`.
- [x] `eda_user_profile` (una fila por usuario), con la marca de usuario observable (primera sesión ≥ 30 días antes del fin).
- [x] Métricas de spec 03 §3 en la data card (`info`): pasos, hits por sesión (mediana, media, p90), sesiones por usuario (solo
      observables), usuarios de una sola sesión, `session_goal_rate_pct` y `user_goal_rate_pct` (solo journeys con meta).
- [x] Métrica `goal_without_attempt_pct` (sesiones que logran la meta sin pasar por un nodo de intento) en la data card. La oración del hallazgo (> 1 %) la escribe JA-15.
- [x] Test: `user_goal_rate_pct` ≥ `session_goal_rate_pct` (propiedad con hypothesis sobre sesiones chicas).
- [x] Engagement y educativo: las columnas de meta quedan nulas y no hay filas de meta en la data card.

**Spec:** 03 §3, 01 §5.5. **Depende de:** JA-11.

---

## JA-13 · Qué miran, quién visita y estabilidad de páginas

**Como** analista, **quiero** saber qué páginas concentran el tráfico, cómo cambia el mix por semana y qué páginas son
inestables, **para** no confundir un cambio de tracking con un cambio de comportamiento.

**Criterios de aceptación**
- [x] `eda_state_weekly` (`week, state, sessions, week_sessions, share, complete_week`); semanas lunes–domingo.
- [x] Participación en vistas por nodo y concentración (páginas que cubren el 80 % de las sesiones, con
      `ja.stats.paths_for_share`).
- [x] Mix semanal de cada segmento; `max_weekly_<segmento>_share_swing_pts` y `users_with_multiple_<segmento>_values_pct` en la
      data card; `users_observable_pct`.
- [x] `eda_state_stability` con las columnas y flags de spec 03 §5 (`late_start`, `early_end`, `gaps`, `volatile`,
      `level_shift`, `low_volume`), solo sobre semanas completas.
- [x] Data card: `states_appearing_late_or_ending_early` y `unstable_states` con sus umbrales.
- [x] Test por flag con una serie semanal escrita a mano.
- [x] Verdad plantada: la página destino de la semana de deriva (p. ej. "Mapa de sedes" en `eventos`) existe desde el primer
      día, así que **no** sale `late_start`: la deriva es un link nuevo, no una página nueva (eso lo detecta JA-14).

**Spec:** 03 §2, §4, §5. **Depende de:** JA-12.

---

## JA-14 · Deriva de navegación (`eda_navigation_drift`)

**Como** analista, **quiero** detectar las semanas en que cambió la forma de navegar, **para** separar un rediseño o un link nuevo
de un cambio en el mix de tráfico.

**Criterios de aceptación**
- [x] `eda_navigation_drift` por semana con `js_flow`, `js_joint`, `js_entry` (JS base 2 con `ja.stats.js_divergence`),
      `js_flow_noise` (simulación multinomial con la distribución de la ventana, generador `rng_for(run.seed, "explore.drift")`,
      50 réplicas, mediana), `js_flow_excess`, `flow_z`, `is_drift_week` (`flow_z` > 3.5) y `top_drift_node`.
- [x] Data card: `navigation_drift_weeks` (1 / 3) y `median_weekly_flow_divergence`.
- [x] Determinismo: dos corridas → `ALL IDENTICAL` (la simulación no usa el generador global).
- [x] Test chico: un grafo de 3 páginas con una semana en la que aparece un link nuevo → esa semana es la única con deriva.
- [ ] Verdad plantada, en los 4 journeys: la semana del 2026-06-29 tiene `is_drift_week = true` y `top_drift_node` = la página
      de origen de `_truth.json` (`Calendario`, `Noticias`, `Índice`, `Inicio guía`); ninguna otra semana completa sale con
      deriva (o el PR muestra cuáles y por qué).
      **3 de 4:** en `articulos` el destino cae en `other_label` por el tope y la deriva no se ve (PR de JA-14, spec 03 §6).

**Spec:** 03 §6, 08 §2.1, §5. **Depende de:** JA-13.

---

## JA-15 · Hallazgos y resumen (`eda_findings`, `eda_summary`)

**Como** analista, **quiero** los hallazgos en oraciones y un resumen con los números, **para** leer Explore en un minuto y que
un agente pueda redactar sin inventar.

**Criterios de aceptación**
- [x] `eda_findings` con las columnas de spec 03 §7; una regla por hallazgo, cada una con su test (dispara / no dispara).
- [x] Hallazgos mínimos: chequeos en `warn`/`fail`, días faltantes e inusuales, semanas de deriva, salto de mix > 10 pts,
      páginas inestables, meta lograda sin intento (> 1 %), usuarios no observables (caveat).
- [x] Orden de lectura determinista: severidad → categoría → `finding_id`.
- [x] `eda_summary`: `facts_json` (journey, config, volumen, calidad, cobertura, nodos, segmentos, sesiones, usuarios, meta),
      `brief_markdown` y `n_findings`.
- [x] Test: todo número de `brief_markdown` existe en `facts_json` o en `eda_findings.value`; ningún texto usa lenguaje causal
      (lista de palabras prohibidas en inglés en el test: *causes, drives, leads to, results in, because of*…).
- [x] `headline` y `brief_markdown` en inglés (D5).
- [ ] Verdad plantada: los 4 journeys tienen hallazgos de día faltante, día inusual y semana de deriva.
      **Día faltante e inusual en los 4; deriva en 3** (`articulos`, ver JA-14).

**Spec:** 03 §7, 00 (principios). **Depende de:** JA-14.
**Fuera de alcance:** redacción con IA; el reporte HTML (tanda 06).

---

## JA-16 · Explore en el harness: verdad plantada recuperada y métricas

**Como** desarrollador, **quiero** que el harness confirme que Explore recupera lo plantado y que lo publique, **para** tener la
evidencia en cada PR y en la página del portafolio.

**Criterios de aceptación**
- [x] `ja verify truth <dir>` (o extensión de `ja verify`): compara la salida de Explore con `_truth.json` y lista cada efecto
      como `recovered` / `missed` (calidad, día faltante, pico, deriva).
- [x] Corre en `just regression` para los 4 journeys; falla si algún efecto de Explore sale `missed`.
- [x] `metrics.extra.json` generado por `just regression` con `extra.planted_truth_recovered` / `planted_truth_total` y tiempos
      por etapa. Llega al job `metrics` como artefacto gracias a `ci-standard` **v1.1.0** (CS-08); verificar en el artefacto
      `portfolio-metrics` del run que el campo `extra` aparece. **Verificado** en el run 48895752687 de #18.
- [x] `harness/README.md` y `docs/spec/08-harness.md` §2.1 dicen qué efectos verifica Explore.

**Spec:** 08 §2.1, §4, §6. **Depende de:** JA-15 y `ci-standard` v1.1.0 (CS-08).

---

## Decisiones de la revisión (2026-12-10)

- **D1 · `eda_base`.** Hits **limpios** de la ventana con las columnas de `events` + `date`, `week`, `hour`. Los conteos de la
  fuente cruda van solo a la data card; no se guarda una tabla de la fuente sin limpiar.
- **D2 · Denominadores.** Chequeos de fuente (nulos, ilegibles, futuros, duplicados, placeholders, espacios, mayúsculas, `dwell`)
  sobre **todas las filas leídas** (`run.json` → `source.rows_read`); el resto, sobre la ventana. Cada fila de la data card dice
  su denominador en `note`.
- **D3 · Umbrales.** Constantes en un único módulo `ja.explore.thresholds`, con un test que las compara con la tabla de spec 03 §2
  para que no se separen. Si algún journey necesita otros, se propone un bloque `explore.thresholds` en la spec 02.
- **D4 · `same_second_same_state_rows`.** Se cuenta sobre `events` normalizados. El generador agrega a `_truth.json` el conteo
  observable; los parquet no cambian (test de hash).
- **D5 · Idioma.** `headline`, `brief_markdown` y cualquier texto que llegue a reportes o al portafolio, en **inglés**. Mensajes
  de la CLI, specs e historias, en español. Se actualiza la regla de idioma del `CLAUDE.md` del proyecto en JA-15.

## Al cerrar la tanda

- Resumen en el PR de JA-16: verdad plantada recuperada por journey y precisiones hechas a la spec 03.
- Proponer la tanda 03 (Friction I) a partir de `docs/spec/04-friction.md`.
