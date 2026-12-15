# Tanda 05 · Paths: rutas, ranking, entropía, crédito y valor de navegación

**Objetivo de la tanda:** al cerrarla, `uv run ja run configs/<journey>.json` produce las tablas de `docs/spec/05-paths.md`
para los 4 journeys sintéticos, por meta y por grupo:

- rutas y su ranking (`path_summary`) y su diversidad (`path_entropy`);
- el crédito por página (`attribution`), con reglas simples para comparar;
- el valor de navegación (`page_value`);
- los intervalos por bootstrap de usuario del crédito y del valor.

Con esto se verifican los dos efectos plantados que faltan: la ruta transitada y poco eficiente (`worse_route`) y el crédito de la
página que sube la meta (`goal_booster`).

Orden obligatorio: JA-33 → JA-34 → JA-35 → JA-36 → JA-37 → JA-38 → JA-39 → JA-40.

Reglas que valen para toda la tanda (las de la tanda 04 siguen):

- **Etapa `paths`** en `ja run`, después de Friction, con tiempo propio en `run.json` → `timings_secs`.
- **Por meta:** cada análisis se repite para la primaria (si hay) y para cada meta `return`, con columna `goal`. En las metas
  `return`, las sesiones censuradas no cuentan.
- **Grupos:** los de `ja.friction.groups`, más los `extra_segments` de cada meta. Cada análisis queda en `segment_coverage`
  con `stage = paths`.
- **Golden:** cada historia cambia **solo** las tablas que agrega; Builder, Explore y Friction siguen `ALL IDENTICAL`.
- **Floats:** lo que sale de álgebra lineal, `log` o azar se redondea a 10 decimales, sin BLAS donde decida un valor.
- **Redacción:** una ruta o página "va de la mano con" la meta; nunca "hace que" se llegue.
- **Fuera de alcance:** historial (`as_of_date`) y páginas resumidas (tanda 06).

---

## JA-33 · Base de Paths: clave de ruta, metas y grupos

**Como** analista, **quiero** que cada sesión tenga una ruta legible y comparable, **para** juntar las que hicieron el mismo
recorrido.

**Criterios de aceptación**
- [x] Paquete `ja.paths`, etapa `paths` en `ja run` y `segment_coverage` con `stage` = `friction` / `paths`.
- [x] Clave de ruta (spec 05 §1): agrupa con `path_grouping.map` y `unmapped_label`, colapsa las repeticiones seguidas que eso
      genere y corta a `max_steps` (más larga → termina en "…", `route_steps` = `max_steps + 1`).
- [x] Meta primaria: solo la parte de descubrimiento, cortada antes de la meta y sin `key_exclude`. Sin ningún paso →
      "(funnel only — no discovery)". Metas `return`: la ruta completa.
- [x] Los grupos de una meta suman sus `extra_segments` (p. ej. `achieved_primary_goal`), solo para esa meta.
- [x] Test a mano: agrupación con colapso, corte con "…", exclusión del embudo y sesión solo de embudo.

**Spec:** 05 §1, 02 §3. **Depende de:** tanda 04.

---

## JA-34 · Ranking de rutas (`path_summary` I)

**Como** analista, **quiero** saber qué rutas rinden mejor o peor que el promedio, **para** no confundir una ruta chica con suerte
con una sólida.

**Criterios de aceptación**
- [x] `path_summary` (core, ruta × meta × grupo): `path_key, route_steps, sessions, users, goal_sessions, goal_rate`, Wilson por
      sesiones (`ci_low`, `ci_high`) y por usuarios (`ci_low_users`, `ci_high_users`).
- [x] `base_rate` (sin "funnel only"), `base_rate_same_length` y `efficiency_tier` (`better` / `similar` / `worse`).
- [x] `eligible`, `low_confidence`, `efficiency_rank` (solo elegibles, por `ci_low`) y `volume_rank`, con los desempates de la spec.
- [x] "(funnel only — no discovery)" se reporta, sin ranking ni peso en la base.
- [x] Propiedad: Σ `sessions` por meta y grupo = sesiones del grupo que cuentan para la meta.
- [x] Test a mano: una ruta chica con 100 % no le gana a una grande y sólida.

**Spec:** 05 §1.1, 09 D07–D09. **Depende de:** JA-33.

---

## JA-35 · Comportamiento en la ruta y diversidad (`path_summary` II, `path_entropy`)

**Como** analista, **quiero** ver cuánta vuelta hay en cada ruta y qué tan repartido está el recorrido, **para** saber si hay un
camino típico o cada quien hace el suyo.

**Criterios de aceptación**
- [x] `avg_steps, avg_revisits, avg_pingpong, pct_with_loop, loops_per_session`, medidos según D4.
- [x] `friction` (Low / Medium / High) por terciles de `loops_per_session` entre rutas elegibles, con la regla de D5 cuando hay
      pocas.
- [x] `path_entropy` (core): por meta, grupo y `group` ∈ {all, achieved, not_achieved}, con `ja.stats` (`entropy_bits`,
      `normalized_entropy`, `paths_for_share`).
- [x] El KPI "X de las 5 rutas más transitadas rinden peor que el promedio" se puede leer de `volume_rank` y `efficiency_tier`
      (test), sin tabla nueva.
- [x] Test a mano de la entropía por grupo y de los terciles.

**Spec:** 05 §1.1, §1.2, 09 D10. **Depende de:** JA-34.

---

## JA-36 · Crédito por página (`attribution` I: removal effect)

**Como** analista, **quiero** saber cuánto baja la llegada a la meta si una página desaparece, **para** ver qué páginas van de la
mano con el éxito más allá de la última visitada.

**Criterios de aceptación**
- [x] Cadena por meta: la primaria usa la de JA-25 y las `return` la de D2, con la misma validación obligatoria desde `Start`.
- [x] `attribution` (core, página × meta × grupo): `sessions_with_state, is_content, p_goal_from_start, removal_effect,
      removal_share, content_share, removal_effect_per_reach` (D1: `removal_effect` ÷ `session_reach` de la página; "ayuda a quien
      pasa", separado de "ayuda mucho porque pasan muchos").
- [x] `is_content` = sin estructurales, nodos de inicio, terminales ni páginas con menos de `min_page_sessions`.
- [x] Si p(meta | `Start`) = 0, los efectos son 0 y los shares, nulos.
- [x] Test a mano en un grafo chico: el removal effect coincide con quitar la página de verdad y volver a resolver.

**Spec:** 05 §2, 09 D11. **Depende de:** JA-35.

---

## JA-37 · Reglas simples para comparar (`attribution` II)

**Como** analista, **quiero** el crédito por primera página, última y reparto lineal, **para** ver si el removal effect cuenta la
misma historia.

**Criterios de aceptación**
- [x] `first_touch, last_touch, linear` y sus versiones `_content`, sobre las sesiones que logran la meta, con la definición de D6.
- [x] Cada regla suma 1 por meta y grupo, o es nula si nadie la logra (test).
- [x] El PR muestra en eventos qué páginas tienen crédito alto y `last_touch_content` bajo: trabajan antes en la visita.
- [x] Test a mano con 3 sesiones.

**Spec:** 05 §2. **Depende de:** JA-36.

---

## JA-38 · Valor de navegación (`page_value`)

**Como** analista de un journey sin meta, **quiero** saber cuántos pasos por sesión se perderían sin cada página, **para** tener un
"crédito" que no dependa de una conversión.

**Criterios de aceptación**
- [x] `page_value` (detalle, página × grupo, todos los journeys): `depth_loss_steps, depth_loss_share, value_share` (entre páginas
      de contenido) y `expected_steps_from_start`.
- [x] Quitar una página = quien iba a ella se va a `Exit site`, como en JA-36.
- [x] `expected_steps_from_start` = promedio observado (1e-9), con la misma falla de corrida de JA-25.
- [x] Test a mano en el mismo grafo de JA-36.

**Spec:** 05 §3. **Depende de:** JA-37.

---

## JA-39 · Intervalos por bootstrap de usuario

**Como** analista, **quiero** un intervalo para el crédito y el valor de cada página, **para** no leer como diferencia lo que es
ruido.

**Criterios de aceptación**
- [ ] `re_low`, `re_high` en `attribution` y `dl_low`, `dl_high` en `page_value`: percentiles 2.5 y 97.5 de `bootstrap_reps`
      réplicas que remuestrean **usuarios** (N06, D3).
- [ ] Solo en grupos con ≥ `min_bootstrap_sessions`; en los demás, nulos y registrados en `segment_coverage`.
- [ ] Azar desde `rng_for(seed, "paths.bootstrap/<meta>/<grupo>")`: dos corridas dan `ALL IDENTICAL`, también entre Windows y Linux.
- [ ] Test: con un usuario por sesión y muchas réplicas, el intervalo contiene el valor puntual; con sesiones repetidas de los
      mismos usuarios, es más ancho que remuestreando sesiones.
- [ ] El PR dice cuánto sube el tiempo de la etapa.

**Spec:** 05 §2, §3, 09 N06. **Depende de:** JA-38.

---

## JA-40 · Paths en el harness: verificador y verdad plantada

**Como** desarrollador, **quiero** una segunda implementación de las rutas y del crédito, y que lo plantado se recupere, **para**
confiar en el ranking.

**Criterios de aceptación**
- [ ] `ja verify paths <dir>`: Python puro, sin código de `ja.paths`. Rehace la clave de ruta, volúmenes, tasas y `efficiency_tier`
      de `path_summary` en `ALL`, y el `removal_effect` de la primaria quitando cada página y eliminando estados
      (`ja.harness.verifiers.markov`). Exige 0 diferencias.
- [ ] Tests que mutan una celda de cada tabla y exigen que lo detecte.
- [ ] `ja verify truth` agrega `worse_route` (los 4 journeys) y el crédito de `goal_booster` según D1 (mayor `removal_effect_per_reach` entre páginas de contenido de `eventos` en `ALL`).
- [ ] `worse_route` según D7: la fila exacta de la ruta plantada es elegible y `efficiency_tier = worse` en los 4 journeys.
- [ ] `just regression` corre `verify paths`; `harness/README.md` y spec 08 §2.1 y §4 lo dicen.

**Spec:** 08 §2.1, §4. **Depende de:** JA-39.

---

## Decisiones de la revisión (2026-12-14)

- **D1 · Crédito del booster.** Opción (a). Se agrega `removal_effect_per_reach` a `attribution` y el booster se verifica con
  ella. `content_share` no cambia. La spec 05 §2 y la 08 §2.1 se actualizan en JA-36 y JA-40: el removal effect mide "cuánto
  se pierde en total" y crece con el tráfico; el nuevo mide "cuánto ayuda a quien pasa". Los reportes mostrarán los dos.
- **D2 · Cadena de una meta `return`.** Se acepta: el último paso va a un absorbente `Returned` o a `Exit site`; sin corte en
  terminales; sin sesiones censuradas. Quitar una página manda a `Exit site` a quien iba a ella.
- **D3 · Bootstrap.** Se acepta: solo por usuario (N06). Dirichlet se borra de la spec 05 §2 en JA-39.
- **D4 · Comportamiento en la ruta.** Se acepta: solo en los pasos que forman la ruta, con nodos originales y sin el corte de
  `max_steps`.
- **D5 · Terciles con pocas rutas.** Se acepta: `friction` nulo con menos de 3 rutas elegibles. Los mínimos de volumen no se bajan.
- **D6 · Reglas simples.** Se acepta: pasos antes de la meta (toda la sesión en `return`); `linear` reparte entre páginas
  distintas; `_content` aplica la misma regla solo sobre páginas de contenido.
- **D7 · Ruta plantada.** Se acepta verificar la fila exacta de la tabla del sondeo, con dos condiciones: elegible y
  `efficiency_tier = worse`.
- **D8 · Retornos.** Se acepta: sin tabla nueva; la tasa de retorno por grupo es `base_rate` de la meta `return` en
  `path_summary`, con `visit_type` y `achieved_primary_goal` como grupos.

## Al cerrar la tanda

- Resumen en el PR de JA-40: verdad plantada, rutas mejores y peores por journey y acuerdo entre el crédito y las reglas simples.
- Proponer la tanda 06 (Reportes, spec 07).
