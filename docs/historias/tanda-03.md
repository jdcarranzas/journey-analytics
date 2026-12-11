# Tanda 03 · Friction I: profundidad, actividad, fricción, engagement, transiciones y embudos

**Objetivo de la tanda:** al cerrarla, `uv run ja run configs/<journey>.json` produce las tablas de Friction de
`docs/spec/04-friction.md` §1–§6 para los 4 journeys sintéticos, para `ALL` y por segmento, y Friction **recupera la
verdad plantada que le toca**:
- la página con ida y vuelta inflada **y costo** sale `friction_reading = friction` ("Posible fricción"): `Comparador` en
  `eventos` y `portada`, `Lista de lectura` en `articulos`, `Glosario` en `guia`;
- la página con ida y vuelta inflada **sin costo** sale `navigation` ("Explorando"): `Galería` en los tres primeros y
  `Calculadora` en `guia`.

Un verificador independiente recalcula la tasa de fricción y sus componentes por página con 0 diferencias (spec 08 §4.2).

Orden obligatorio: JA-17 → JA-18 → JA-19 → JA-20 → JA-21 → JA-22 → JA-23 → JA-24.

Reglas que valen para toda la tanda:
- Etapa `friction` en `ja run`, después de Explore, con tiempo propio en `run.json` → `timings_secs`.
- Todo sobre `runs` y `sessions` **de la ventana** (las sesiones del journey, como los perfiles de JA-12).
- Tablas agregadas con `segment`, `segment_value` (`ALL`/`ALL` o el segmento y su valor, spec 07 §1.1). Los grupos con
  menos de `thresholds.min_segment_sessions` sesiones se saltan y quedan registrados en `segment_coverage`.
- Cada historia agrega tablas: el golden cambia **solo** por las tablas nuevas (Builder y Explore siguen `ALL
  IDENTICAL`) y el PR corre `just golden-update` y lo explica.
- Las funciones estadísticas nuevas (Newcombe, Welch, Poisson exacto) van a `ja.stats`, puras y con tests contra valores
  calculados a mano.
- Las columnas float que salen de `log`, `exp` o de scipy se redondean a 10 decimales antes de guardar (lección de JA-14:
  `log2` difiere en el último ulp entre Windows y Linux, y el golden se rompe en CI).
- Todo texto o etiqueta para el lector, en inglés; redacción de asociación, nunca de causa.

---

## JA-17 · Base de Friction: grupos, `segment_coverage` y profundidad (`engagement_depth`)

**Como** analista, **quiero** saber hasta qué paso llega la gente, en total y por grupo, **para** leer el resto de Friction
contra la profundidad típica.

**Criterios de aceptación**
- [ ] Paquete `ja.friction` y etapa `friction` en `ja run`.
- [ ] Grupos: `ALL` + un grupo por valor de cada segmento de `segments_all` (incluye `visit_type`). Helper único que
      reparte las sesiones de la ventana en grupos y que reusan todas las historias de la tanda.
- [ ] `segment_coverage` (`stage, analysis, segment, segment_value, sessions, status (included | skipped), reason`):
      una fila por análisis × grupo; `skipped` si el grupo tiene menos de `min_segment_sessions` sesiones.
- [ ] `engagement_depth` por grupo y k = 1…`max_position`: `reach_steps` (S(k), % de sesiones con ≥ k pasos) y
      `reach_distinct_pages` (≥ k páginas distintas). S(1) = 100 %.
- [ ] KPI "se van tras la primera página" = 100 % − S(2), en la tabla (columna o fila; el PR lo precisa en la spec).
- [ ] Test con sesiones escritas a mano (S(k) y páginas distintas), y propiedad con hypothesis: S(k) no crece con k.

**Spec:** 04 §1, 07 §1.1, §1.3. **Depende de:** JA-16.
**Fuera de alcance:** `step_metrics` (JA-18).

---

## JA-18 · Actividad por página (`step_metrics` I)

**Como** analista, **quiero** ver por página cuántas sesiones la visitan, cuántas entran o salen ahí y cuánto tiempo pasan,
**para** ubicar las páginas grandes y las de salida antes de hablar de fricción.

**Criterios de aceptación**
- [ ] `step_metrics` (core, una fila por página × grupo) con las columnas de spec 04 §2: `sessions`, `visits`, `entries`,
      `entry_share`, `session_reach`, `exit_rate`, `to_other_terminal_rate`, `revisit_rate`, `pingpong_rate`, `p50_secs`.
- [ ] `is_structural` por página (derivado `structural_nodes` de la config).
- [ ] Denominadores escritos en la spec (p. ej. `exit_rate` sobre visitas; `session_reach` sobre sesiones del grupo).
- [ ] `p50_secs` con `secs_to_next` del Builder; un paso sin siguiente (salida) no entra en la mediana.
- [ ] Test con 3–4 sesiones a mano que cubra entrada, salida, terminal, revisita y ping-pong.

**Spec:** 04 §2, 01 §5. **Depende de:** JA-17.

---

## JA-19 · Fricción: volver en vez de avanzar (`step_metrics` II, `friction_pairs`)

**Como** analista, **quiero** saber qué páginas hacen volver atrás más que la página de contenido típica, **para** separar las
idas y vueltas normales de las que no lo son.

**Criterios de aceptación**
- [ ] Por página y grupo, sobre las **llegadas** (visitas que vienen de otra página): `arrivals`, `friction_score`
      (= `bounce_back_rate` + `other_backtrack_rate`), `exit_after_arrival_rate`, `forward_rate`; las tres salidas suman
      100 % (test).
- [ ] `friction_ci_low` / `friction_ci_high` con `ja.stats.wilson` (95 %); `quick_bounce_rate` (vuelve al origen en < 10 s).
- [ ] Referencia de la página de contenido típica (`base_friction`, `base_quick_bounce`, `base_exit_after_arrival`): todas
      las páginas de contenido juntas, sin estructurales. `friction_tier` = `above` / `below` / `typical`.
- [ ] `friction_pairs` (A → B): `bounce_back_rate`, `p_back_baseline` (llegadas a B desde un origen distinto de A),
      `bounce_lift`. Test: un par sin rebote real da lift ≈ 1.
- [ ] Test de los tres resultados y del lift con sesiones a mano; la llegada se define sobre `runs` (pasos colapsados).
- [ ] Verdad plantada: las dos páginas plantadas de cada journey salen `friction_tier = above` en `ALL`.

**Spec:** 04 §3. **Depende de:** JA-18.

---

## JA-20 · ¿Volver cuesta algo? y lectura (`friction_reading`)

**Como** analista, **quiero** saber si volver atrás va de la mano con menos meta o sesiones más cortas, **para** distinguir
"Posible fricción" de "Explorando".

**Criterios de aceptación**
- [ ] `ja.stats.newcombe_diff` (IC de diferencia de proporciones con Wilson) y `ja.stats.welch_diff` (IC de diferencia de
      medias), con tests contra valores calculados a mano.
- [ ] Por página de contenido: los dos grupos de llegadas que **siguen explorando contenido** (vuelven / avanzan a contenido
      nuevo; salidas y pasos estructurales fuera de ambos); `goal_rate_backtracked`, `goal_rate_content`,
      `remaining_steps_backtracked`, `remaining_steps_content`, `friction_cost_pts` y `friction_cost_steps` con sus
      intervalos; significativo si el IC 95 % excluye 0.
- [ ] `friction_reading` con la tabla de spec 04 §3.2 (`friction`, `friction_small`, `navigation`, `typical`, `low`,
      `structural`, `insufficient` con `min_page_sessions`), con un test por valor.
- [ ] En journeys sin meta, solo `friction_cost_steps` (las columnas de meta quedan nulas).
- [ ] **Verdad plantada, en los 4 journeys:** la página con costo sale `friction` y la página sin costo sale `navigation`.

**Spec:** 04 §3.1, §3.2. **Depende de:** JA-19.
**Fuera de alcance:** las etiquetas cortas "Se van al llegar", "Rebote rápido" y "Debajo de lo esperado" (necesitan umbral;
ver P1) y la página resumida (tanda 06).

---

## JA-21 · Fricción por sesión y loops (`loops`)

**Como** analista, **quiero** ver cuánto se vuelve atrás en cada sesión y qué idas y vueltas se repiten, **para** encontrar
loops que apuntan a problemas de acceso.

**Criterios de aceptación**
- [ ] Por sesión: `session_friction_score` (backtracks ÷ llegadas; nulo en sesiones de un paso) y
      `pre_goal_friction_score` (antes de la meta). Viven en una tabla de detalle de esta tanda; `session_scores` es de la
      tanda 04, que las reusa (el PR dice dónde quedaron).
- [ ] % de sesiones multipágina con al menos un ir y volver, por grupo.
- [ ] `loops`: patrones A → B → A (`returns_to`, `via`, `loops`, `sessions`, `share_of_sessions`), con desempate
      determinista; marca si `via` es estructural.
- [ ] Test a mano: una sesión con dos loops distintos y uno repetido.

**Spec:** 04 §3.3. **Depende de:** JA-20.

---

## JA-22 · ¿Qué páginas hacen que la gente siga? (`engagement_by_position`)

**Como** analista de un journey de engagement, **quiero** comparar cada página con la página promedio **en el mismo paso**,
**para** no confundir "está al principio" con "hace que la gente se vaya".

**Criterios de aceptación**
- [ ] `engagement_by_position` con las columnas de spec 04 §4, posiciones 1…`max_position`; `low_confidence` si la celda
      tiene menos de `min_position_visits` visitas.
- [ ] `engagement_index` = Σ continuaciones observadas ÷ Σ esperadas, con intervalo de Poisson exacto
      (`ja.stats.poisson_ci`, test a mano) y `engagement_reading` = `above` / `below` / `typical`, en `step_metrics`.
- [ ] `avg_remaining_steps` observado. `expected_remaining_steps` (Markov) queda para la tanda 04.
- [ ] Test: una página que siempre continúa en una posición con base baja sale `above`; la estandarización indirecta
      reproduce a mano un caso de 2 páginas × 2 posiciones.

**Spec:** 04 §4. **Depende de:** JA-21.

---

## JA-23 · A dónde va la gente después (`edges`) y embudos (`funnel_summary`)

**Como** analista, **quiero** las transiciones entre páginas y el resultado de cada embudo, **para** ver qué pasa desde cada
página y cuántos terminan el proceso.

**Criterios de aceptación**
- [ ] `edges` (`src, dst, transitions, sessions, prob`) por grupo, sobre `runs`; `prob` suma 1 por `src` (test).
- [ ] En `step_metrics`: `next_step_entropy` (bits, `ja.stats.entropy_bits`), `next_step_choices` = 2^entropía,
      `top_next_state` y `top_next_share` (desempate por nombre).
- [ ] `funnel_summary` (core, solo journeys con `funnels`) con las columnas de spec 04 §6; tasas como fracción.
- [ ] `sessions_completed_without_entry` en `eventos` = 0, coherente con `goal_without_attempt_pct` = 0 de JA-12 (toda
      sesión con registro pasa por "Formulario paso 1"); un caso > 0 en el test a mano.
- [ ] Test de embudo a mano con interrupción y sin interrupción.

**Spec:** 04 §5, §6. **Depende de:** JA-22.
**Fuera de alcance:** red, comunidades y huecos de enlace (tanda 04).

---

## JA-24 · Friction en el harness: verificador independiente y verdad plantada

**Como** desarrollador, **quiero** una segunda implementación de la fricción y que la verdad plantada de Friction se verifique
en cada PR, **para** confiar en la tabla que más se va a leer.

**Criterios de aceptación**
- [ ] `ja verify friction <dir>`: Python puro, sin el código de `ja.friction`, recalcula desde `runs` las llegadas, los tres
      resultados, `friction_score` y sus componentes por página en `ALL`; exige **0 diferencias** (spec 08 §4.2).
- [ ] Tests que mutan una celda de `step_metrics` y exigen que el verificador lo detecte.
- [ ] `ja verify truth` agrega `friction_with_cost` y `backtrack_without_cost` (`recovered` / `missed`); `just regression`
      los corre en los 4 journeys y `planted_truth_total` sube en 8.
- [ ] `harness/README.md` y spec 08 §2.1 y §4 dicen qué verifica Friction.

**Spec:** 08 §2.1, §4. **Depende de:** JA-23.

---

## Preguntas para la revisión

- **P1 · Etiquetas cortas de spec 04 §3.2.** "Se van al llegar" (alta `exit_after_arrival_rate`), "Rebote rápido" y
  "Debajo de lo esperado" no tienen umbral en la spec. Propuesta: la misma regla de `friction_tier` (todo el intervalo de
  Wilson por encima de la referencia de contenido) para la salida al llegar y el rebote rápido; "Debajo de lo esperado" =
  `engagement_reading = below`. Si se acepta, entran en JA-20 y JA-22.
- **P2 · Deriva de `articulos` (de JA-14).** El generador planta la deriva hacia "Artículo 30", que queda fuera del tope
  de 30 nodos, y Explore la reporta `masked`. Propuesta: una historia corta antes de JA-17 que mueva el destino a una
  página que sobreviva al tope (p. ej. "Artículo 05"). Cambia el parquet y todo el golden de `articulos`.
- **P3 · Rebote del 2026-05-13 (de JA-15).** El día siguiente al faltante sale inusual en los 4 journeys. ¿Es un hallazgo
  legítimo (el generador corre de día las visitas del día faltante) o se corrige en el generador?
- **P4 · `null_channel_pct` en `critical` (de JA-11/JA-15).** La fuente anota el canal solo en algunos hits. ¿Bloque
  `explore.thresholds` por journey (D3) o se deja como está?
- **P5 · Grupos por segmento.** Con `min_segment_sessions` = 1000 y unas 6–8 mil sesiones por ventana, varios valores de
  segmento quedarán `skipped`. ¿Se baja el default para los journeys sintéticos (por config) o se deja y se lee
  `segment_coverage`?

## Al cerrar la tanda

- Resumen en el PR de JA-24: verdad plantada de Friction recuperada por journey y precisiones hechas a la spec 04.
- Proponer la tanda 04 (Friction II: Markov, red, scores, validación del score) a partir de spec 04 §7–§9.
