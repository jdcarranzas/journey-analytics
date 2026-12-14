# Tanda 03 · Friction I: profundidad, actividad, fricción, engagement, transiciones y embudos

**Objetivo de la tanda:** al cerrarla, `uv run ja run configs/<journey>.json` produce las tablas de Friction de
`docs/spec/04-friction.md` §1–§6 para los 4 journeys sintéticos, para `ALL` y por segmento, y Friction **recupera la
verdad plantada que le toca**:
- la página con ida y vuelta inflada **y costo** sale `friction_reading = friction` ("Posible fricción"): `Comparador` en
  `eventos` y `portada`, `Lista de lectura` en `articulos`, `Glosario` en `guia`;
- la página con ida y vuelta inflada **sin costo** sale `navigation` ("Explorando"): `Galería` en los tres primeros y
  `Calculadora` en `guia`.

Un verificador independiente recalcula la tasa de fricción y sus componentes por página con 0 diferencias (spec 08 §4.2).

Orden obligatorio: JA-16a → JA-16b → JA-17 → JA-18 → JA-19 → JA-20 → JA-21 → JA-22 → JA-23 → JA-24.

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

## JA-16a · Generador: deriva dentro del tope y día faltante sin visitas desplazadas (D2, D3)

**Como** desarrollador, **quiero** que la verdad plantada sea detectable y que el generador no produzca efectos que nadie
plantó, **para** que el harness mida al motor y no los errores del generador.

**Criterios de aceptación**
- [x] En `articulos`, el destino de la deriva pasa de "Artículo 30" a una página que sobrevive al tope de 30 nodos (p. ej.
      "Artículo 05") → quedó **"Autor"**, un link nuevo de verdad (ver el PR); en general, el generador valida que **todo** destino plantado esté dentro del tope o sea un nodo protegido,
      y falla si no.
- [x] El día faltante es **pérdida de datos**: las visitas de ese día se descartan, no se corren al día siguiente.
- [x] `ja verify truth` en `articulos`: 18/18 `recovered`, 0 `masked`.
- [x] `eda_daily`: en los 4 journeys, el único día inusual es el pico plantado (2026-06-17); el 2026-05-13 ya no sale inusual.
      **El 2026-05-13 ya no sale en ninguno; en 3 journeys el único inusual es el pico.** `guia` tiene además el 2026-07-17
      (hits z 3.89, sesiones z 1.99): azar del generador que ya estaba antes; no se cambió la semilla (PR de JA-16a).
      **Aceptado en la revisión de la tanda 04 (T2):** es azar real del generador y se deja a la vista.
- [x] Sube `generator_version` en `_truth.json`; el PR regenera los parquet y el golden, y lista qué tablas cambiaron en cada
      journey y por qué.

**Spec:** 08 §2, §2.1. **Depende de:** JA-16.

---

## JA-16b · Chequeo de segmentos a nivel de sesión (D4)

**Como** analista, **quiero** que el chequeo de nulos de un segmento mida lo que de verdad afecta los resultados, **para** que la
data card no abra con una alerta crítica que no lo es.

**Contexto.** La sesión toma el **primer valor no nulo** de cada segmento (spec 01 §5.6), así que un hit sin canal no es un
problema si la sesión tiene canal en otro hit. Medido por hit, `null_channel_pct` sale ~35 % en `critical` en los 4 journeys.

**Criterios de aceptación**
- [x] ADR `docs/adr/0001-chequeo-de-segmentos-por-sesion.md` (contexto, decisión, alternativas: umbral por journey o dejarlo).
- [x] `null_<segmento>_pct` (por hit) pasa a `info`; nuevo chequeo `sessions_without_<segmento>_pct` = % de sesiones sin ningún
      valor del segmento (quedan `unknown`), con warn / fail 1 % / 5 %.
- [x] Spec 03 §2 actualizada en el mismo PR; `ja.explore.thresholds` y su test de concordancia con la spec, también.
- [x] Los hallazgos de JA-15 usan el chequeo nuevo; en los 4 journeys sintéticos ya no hay hallazgo crítico de canal.
- [x] Golden actualizado solo en `eda_data_card`, `eda_findings` y `eda_summary`; Builder y el resto de Explore siguen
      `ALL IDENTICAL`.

**Spec:** 03 §2, §7; 01 §5.6. **Depende de:** JA-16a.

---

## JA-17 · Base de Friction: grupos, `segment_coverage` y profundidad (`engagement_depth`)

**Como** analista, **quiero** saber hasta qué paso llega la gente, en total y por grupo, **para** leer el resto de Friction
contra la profundidad típica.

**Criterios de aceptación**
- [x] Las 4 configs sintéticas fijan `thresholds.min_segment_sessions: 300` (D5); el default del código sigue en 1000.
      `segment_coverage` muestra qué grupos entran con cada valor.
- [x] Paquete `ja.friction` y etapa `friction` en `ja run`.
- [x] Grupos: `ALL` + un grupo por valor de cada segmento de `segments_all` (incluye `visit_type`). Helper único que
      reparte las sesiones de la ventana en grupos y que reusan todas las historias de la tanda.
- [x] `segment_coverage` (`stage, analysis, segment, segment_value, sessions, status (included | skipped), reason`):
      una fila por análisis × grupo; `skipped` si el grupo tiene menos de `min_segment_sessions` sesiones.
- [x] `engagement_depth` por grupo y k = 1…`max_position`: `reach_steps` (S(k), % de sesiones con ≥ k pasos) y
      `reach_distinct_pages` (≥ k páginas distintas). S(1) = 100 %.
- [x] KPI "se van tras la primera página" = 100 % − S(2), en la tabla (columna o fila; el PR lo precisa en la spec).
- [x] Test con sesiones escritas a mano (S(k) y páginas distintas), y propiedad con hypothesis: S(k) no crece con k.

**Spec:** 04 §1, 07 §1.1, §1.3. **Depende de:** JA-16b.
**Fuera de alcance:** `step_metrics` (JA-18).

---

## JA-18 · Actividad por página (`step_metrics` I)

**Como** analista, **quiero** ver por página cuántas sesiones la visitan, cuántas entran o salen ahí y cuánto tiempo pasan,
**para** ubicar las páginas grandes y las de salida antes de hablar de fricción.

**Criterios de aceptación**
- [x] `step_metrics` (core, una fila por página × grupo) con las columnas de spec 04 §2: `sessions`, `visits`, `entries`,
      `entry_share`, `session_reach`, `exit_rate`, `to_other_terminal_rate`, `revisit_rate`, `pingpong_rate`, `p50_secs`.
- [x] `is_structural` por página (derivado `structural_nodes` de la config).
- [x] Denominadores escritos en la spec (p. ej. `exit_rate` sobre visitas; `session_reach` sobre sesiones del grupo).
- [x] `p50_secs` con `secs_to_next` del Builder; un paso sin siguiente (salida) no entra en la mediana.
- [x] Test con 3–4 sesiones a mano que cubra entrada, salida, terminal, revisita y ping-pong.

**Spec:** 04 §2, 01 §5. **Depende de:** JA-17.

---

## JA-19 · Fricción: volver en vez de avanzar (`step_metrics` II, `friction_pairs`)

**Como** analista, **quiero** saber qué páginas hacen volver atrás más que la página de contenido típica, **para** separar las
idas y vueltas normales de las que no lo son.

**Criterios de aceptación**
- [x] Por página y grupo, sobre las **llegadas** (visitas que vienen de otra página): `arrivals`, `friction_score`
      (= `bounce_back_rate` + `other_backtrack_rate`), `exit_after_arrival_rate`, `forward_rate`; las tres salidas suman
      100 % (test).
- [x] `friction_ci_low` / `friction_ci_high` con `ja.stats.wilson` (95 %); `quick_bounce_rate` (vuelve al origen en < 10 s).
- [x] Referencia de la página de contenido típica (`base_friction`, `base_quick_bounce`, `base_exit_after_arrival`): todas
      las páginas de contenido juntas, sin estructurales. `friction_tier` = `above` / `below` / `typical`.
- [x] `friction_pairs` (A → B): `bounce_back_rate`, `p_back_baseline` (llegadas a B desde un origen distinto de A),
      `bounce_lift`. Test: un par sin rebote real da lift ≈ 1.
- [x] Test de los tres resultados y del lift con sesiones a mano; la llegada se define sobre `runs` (pasos colapsados).
- [x] Verdad plantada: las dos páginas plantadas de cada journey salen `friction_tier = above` en `ALL`.

**Spec:** 04 §3. **Depende de:** JA-18.

---

## JA-20 · ¿Volver cuesta algo? y lectura (`friction_reading`)

**Como** analista, **quiero** saber si volver atrás va de la mano con menos meta o sesiones más cortas, **para** distinguir
"Posible fricción" de "Explorando".

**Criterios de aceptación**
- [x] `ja.stats.newcombe_diff` (IC de diferencia de proporciones con Wilson) y `ja.stats.welch_diff` (IC de diferencia de
      medias), con tests contra valores calculados a mano.
- [x] Por página de contenido: los dos grupos de llegadas que **siguen explorando contenido** (vuelven / avanzan a contenido
      nuevo; salidas y pasos estructurales fuera de ambos); `goal_rate_backtracked`, `goal_rate_content`,
      `remaining_steps_backtracked`, `remaining_steps_content`, `friction_cost_pts` y `friction_cost_steps` con sus
      intervalos; significativo si el IC 95 % excluye 0.
- [x] `friction_reading` con la tabla de spec 04 §3.2 (`friction`, `friction_small`, `navigation`, `typical`, `low`,
      `structural`, `insufficient` con `min_page_sessions`), con un test por valor.
- [x] En journeys sin meta, solo `friction_cost_steps` (las columnas de meta quedan nulas).
- [x] **Verdad plantada, en los 4 journeys:** la página con costo sale `friction` y la página sin costo sale `navigation`.
      **Se cumple en 3 de 4:** las 4 sin costo salen `navigation` y la con costo sale `friction` en eventos, articulos y guia.
      En portada, Comparador sale `friction_small`: costo significativo pero chico (−0.37 pasos, IC −0.62 a −0.13;
      el mínimo es 0.5). Queda para la revisión (PR de JA-20): no se tocó ni el generador ni el umbral.
      **Resuelto en JA-24a (T1):** con el generador v4, Comparador sale `friction` en portada (−0.86 pasos, IC −1.07 a −0.66).

**Spec:** 04 §3.1, §3.2. **Depende de:** JA-19.
- [x] Etiquetas cortas (D1): **Leave on arrival** si todo el intervalo de Wilson de `exit_after_arrival_rate` está sobre
      `base_exit_after_arrival`; **Quick bounce back** si todo el intervalo de `quick_bounce_rate` está sobre `base_quick_bounce`;
      con un test cada una. ("Below expected" entra en JA-22.)

**Fuera de alcance:** la página resumida (tanda 06).

---

## JA-21 · Fricción por sesión y loops (`loops`)

**Como** analista, **quiero** ver cuánto se vuelve atrás en cada sesión y qué idas y vueltas se repiten, **para** encontrar
loops que apuntan a problemas de acceso.

**Criterios de aceptación**
- [x] Por sesión: `session_friction_score` (backtracks ÷ llegadas; nulo en sesiones de un paso) y
      `pre_goal_friction_score` (antes de la meta). Viven en una tabla de detalle de esta tanda; `session_scores` es de la
      tanda 04, que las reusa (el PR dice dónde quedaron).
- [x] % de sesiones multipágina con al menos un ir y volver, por grupo.
- [x] `loops`: patrones A → B → A (`returns_to`, `via`, `loops`, `sessions`, `share_of_sessions`), con desempate
      determinista; marca si `via` es estructural.
- [x] Test a mano: una sesión con dos loops distintos y uno repetido.

**Spec:** 04 §3.3. **Depende de:** JA-20.

---

## JA-22 · ¿Qué páginas hacen que la gente siga? (`engagement_by_position`)

**Como** analista de un journey de engagement, **quiero** comparar cada página con la página promedio **en el mismo paso**,
**para** no confundir "está al principio" con "hace que la gente se vaya".

**Criterios de aceptación**
- [x] `engagement_by_position` con las columnas de spec 04 §4, posiciones 1…`max_position`; `low_confidence` si la celda
      tiene menos de `min_position_visits` visitas.
- [x] `engagement_index` = Σ continuaciones observadas ÷ Σ esperadas, con intervalo de Poisson exacto
      (`ja.stats.poisson_ci`, test a mano) y `engagement_reading` = `above` / `below` / `typical`, en `step_metrics`.
- [x] `avg_remaining_steps` observado. `expected_remaining_steps` (Markov) queda para la tanda 04.
- [x] Test: una página que siempre continúa en una posición con base baja sale `above`; la estandarización indirecta
      reproduce a mano un caso de 2 páginas × 2 posiciones.

- [x] Etiqueta corta **Below expected** = `engagement_reading = below` (D1).

**Spec:** 04 §4. **Depende de:** JA-21.

---

## JA-23 · A dónde va la gente después (`edges`) y embudos (`funnel_summary`)

**Como** analista, **quiero** las transiciones entre páginas y el resultado de cada embudo, **para** ver qué pasa desde cada
página y cuántos terminan el proceso.

**Criterios de aceptación**
- [x] `edges` (`src, dst, transitions, sessions, prob`) por grupo, sobre `runs`; `prob` suma 1 por `src` (test).
- [x] En `step_metrics`: `next_step_entropy` (bits, `ja.stats.entropy_bits`), `next_step_choices` = 2^entropía,
      `top_next_state` y `top_next_share` (desempate por nombre).
- [x] `funnel_summary` (core, solo journeys con `funnels`) con las columnas de spec 04 §6; tasas como fracción.
- [x] `sessions_completed_without_entry` en `eventos` = 0, coherente con `goal_without_attempt_pct` = 0 de JA-12 (toda
      sesión con registro pasa por "Formulario paso 1"); un caso > 0 en el test a mano.
- [x] Test de embudo a mano con interrupción y sin interrupción.

**Spec:** 04 §5, §6. **Depende de:** JA-22.
**Fuera de alcance:** red, comunidades y huecos de enlace (tanda 04).

---

## JA-24 · Friction en el harness: verificador independiente y verdad plantada

**Como** desarrollador, **quiero** una segunda implementación de la fricción y que la verdad plantada de Friction se verifique
en cada PR, **para** confiar en la tabla que más se va a leer.

**Criterios de aceptación**
- [x] `ja verify friction <dir>`: Python puro, sin el código de `ja.friction`, recalcula desde `runs` las llegadas, los tres
      resultados, `friction_score` y sus componentes por página en `ALL`; exige **0 diferencias** (spec 08 §4.2).
- [x] Tests que mutan una celda de `step_metrics` y exigen que el verificador lo detecte.
- [x] `ja verify truth` agrega `friction_with_cost` y `backtrack_without_cost` (`recovered` / `missed`); `just regression`
      los corre en los 4 journeys y `planted_truth_total` sube en 8.
      **Hecho, con un estado nuevo `weak`** (no falla, como `masked`): `planted_truth_total` = 80 (+8), 79 `recovered`
      y 1 `weak` (la página con costo de portada sale `friction_small`, ver JA-20).
- [x] `harness/README.md` y spec 08 §2.1 y §4 dicen qué verifica Friction.

**Spec:** 08 §2.1, §4. **Depende de:** JA-23.

---

## Decisiones de la revisión (2026-12-11)

- **D1 · Etiquetas cortas.** "Leave on arrival" y "Quick bounce back": la misma regla que `friction_tier` (todo el intervalo de
  Wilson por encima de la referencia de contenido). "Below expected" = `engagement_reading = below`. Entran en JA-20 y JA-22.
- **D2 · Deriva de `articulos`.** Error del generador, no del motor: el destino plantado queda fuera del tope. Se corrige en
  JA-16a, y el generador valida que ningún efecto plantado caiga fuera del tope.
- **D3 · Día siguiente al faltante.** También es del generador: un día faltante es pérdida de datos, así que sus visitas se
  descartan en vez de correrse al día siguiente. Va en JA-16a.
- **D4 · `null_channel_pct` en crítico.** No se ajusta el umbral: se corrige el chequeo. Lo que afecta los resultados es la
  sesión sin valor (`sessions_without_<segmento>_pct`), no el hit sin valor. JA-16b con ADR y cambio en spec 03 §2.
- **D5 · Grupos por segmento.** `min_segment_sessions: 300` solo en las configs sintéticas; el default de 1000 se queda para
  datos reales. Va en JA-17.

## Al cerrar la tanda

- Resumen en el PR de JA-24: verdad plantada de Friction recuperada por journey y precisiones hechas a la spec 04.
- Proponer la tanda 04 (Friction II: Markov, red, scores, validación del score) a partir de spec 04 §7–§9.
