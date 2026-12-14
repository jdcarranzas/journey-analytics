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
- [ ] Paquete `ja.paths`, etapa `paths` en `ja run` y `segment_coverage` con `stage` = `friction` / `paths`.
- [ ] Clave de ruta (spec 05 §1): agrupa con `path_grouping.map` y `unmapped_label`, colapsa las repeticiones seguidas que eso
      genere y corta a `max_steps` (más larga → termina en "…", `route_steps` = `max_steps + 1`).
- [ ] Meta primaria: solo la parte de descubrimiento, cortada antes de la meta y sin `key_exclude`. Sin ningún paso →
      "(funnel only — no discovery)". Metas `return`: la ruta completa.
- [ ] Los grupos de una meta suman sus `extra_segments` (p. ej. `achieved_primary_goal`), solo para esa meta.
- [ ] Test a mano: agrupación con colapso, corte con "…", exclusión del embudo y sesión solo de embudo.

**Spec:** 05 §1, 02 §3. **Depende de:** tanda 04.

---

## JA-34 · Ranking de rutas (`path_summary` I)

**Como** analista, **quiero** saber qué rutas rinden mejor o peor que el promedio, **para** no confundir una ruta chica con suerte
con una sólida.

**Criterios de aceptación**
- [ ] `path_summary` (core, ruta × meta × grupo): `path_key, route_steps, sessions, users, goal_sessions, goal_rate`, Wilson por
      sesiones (`ci_low`, `ci_high`) y por usuarios (`ci_low_users`, `ci_high_users`).
- [ ] `base_rate` (sin "funnel only"), `base_rate_same_length` y `efficiency_tier` (`better` / `similar` / `worse`).
- [ ] `eligible`, `low_confidence`, `efficiency_rank` (solo elegibles, por `ci_low`) y `volume_rank`, con los desempates de la spec.
- [ ] "(funnel only — no discovery)" se reporta, sin ranking ni peso en la base.
- [ ] Propiedad: Σ `sessions` por meta y grupo = sesiones del grupo que cuentan para la meta.
- [ ] Test a mano: una ruta chica con 100 % no le gana a una grande y sólida.

**Spec:** 05 §1.1, 09 D07–D09. **Depende de:** JA-33.

---

## JA-35 · Comportamiento en la ruta y diversidad (`path_summary` II, `path_entropy`)

**Como** analista, **quiero** ver cuánta vuelta hay en cada ruta y qué tan repartido está el recorrido, **para** saber si hay un
camino típico o cada quien hace el suyo.

**Criterios de aceptación**
- [ ] `avg_steps, avg_revisits, avg_pingpong, pct_with_loop, loops_per_session`, medidos según P4.
- [ ] `friction` (Low / Medium / High) por terciles de `loops_per_session` entre rutas elegibles, con la regla de P5 cuando hay
      pocas.
- [ ] `path_entropy` (core): por meta, grupo y `group` ∈ {all, achieved, not_achieved}, con `ja.stats` (`entropy_bits`,
      `normalized_entropy`, `paths_for_share`).
- [ ] El KPI "X de las 5 rutas más transitadas rinden peor que el promedio" se puede leer de `volume_rank` y `efficiency_tier`
      (test), sin tabla nueva.
- [ ] Test a mano de la entropía por grupo y de los terciles.

**Spec:** 05 §1.1, §1.2, 09 D10. **Depende de:** JA-34.

---

## JA-36 · Crédito por página (`attribution` I: removal effect)

**Como** analista, **quiero** saber cuánto baja la llegada a la meta si una página desaparece, **para** ver qué páginas van de la
mano con el éxito más allá de la última visitada.

**Criterios de aceptación**
- [ ] Cadena por meta: la primaria usa la de JA-25 y las `return` la de P2, con la misma validación obligatoria desde `Start`.
- [ ] `attribution` (core, página × meta × grupo): `sessions_with_state, is_content, p_goal_from_start, removal_effect,
      removal_share, content_share`.
- [ ] `is_content` = sin estructurales, nodos de inicio, terminales ni páginas con menos de `min_page_sessions`.
- [ ] Si p(meta | `Start`) = 0, los efectos son 0 y los shares, nulos.
- [ ] Test a mano en un grafo chico: el removal effect coincide con quitar la página de verdad y volver a resolver.

**Spec:** 05 §2, 09 D11. **Depende de:** JA-35.

---

## JA-37 · Reglas simples para comparar (`attribution` II)

**Como** analista, **quiero** el crédito por primera página, última y reparto lineal, **para** ver si el removal effect cuenta la
misma historia.

**Criterios de aceptación**
- [ ] `first_touch, last_touch, linear` y sus versiones `_content`, sobre las sesiones que logran la meta, con la definición de P6.
- [ ] Cada regla suma 1 por meta y grupo, o es nula si nadie la logra (test).
- [ ] El PR muestra en eventos qué páginas tienen crédito alto y `last_touch_content` bajo: trabajan antes en la visita.
- [ ] Test a mano con 3 sesiones.

**Spec:** 05 §2. **Depende de:** JA-36.

---

## JA-38 · Valor de navegación (`page_value`)

**Como** analista de un journey sin meta, **quiero** saber cuántos pasos por sesión se perderían sin cada página, **para** tener un
"crédito" que no dependa de una conversión.

**Criterios de aceptación**
- [ ] `page_value` (detalle, página × grupo, todos los journeys): `depth_loss_steps, depth_loss_share, value_share` (entre páginas
      de contenido) y `expected_steps_from_start`.
- [ ] Quitar una página = quien iba a ella se va a `Exit site`, como en JA-36.
- [ ] `expected_steps_from_start` = promedio observado (1e-9), con la misma falla de corrida de JA-25.
- [ ] Test a mano en el mismo grafo de JA-36.

**Spec:** 05 §3. **Depende de:** JA-37.

---

## JA-39 · Intervalos por bootstrap de usuario

**Como** analista, **quiero** un intervalo para el crédito y el valor de cada página, **para** no leer como diferencia lo que es
ruido.

**Criterios de aceptación**
- [ ] `re_low`, `re_high` en `attribution` y `dl_low`, `dl_high` en `page_value`: percentiles 2.5 y 97.5 de `bootstrap_reps`
      réplicas que remuestrean **usuarios** (N06, P3).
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
- [ ] `ja verify truth` agrega `worse_route` (los 4 journeys) y el crédito de `goal_booster` según P1.
- [ ] `just regression` corre `verify paths`; `harness/README.md` y spec 08 §2.1 y §4 lo dicen.

**Spec:** 08 §2.1, §4. **Depende de:** JA-39.

---

## Preguntas para la revisión

- **P1 · El crédito del "booster" no sale como dice la spec.** Spec 08 §2.1 espera que "Guía de requisitos" tenga el **mayor**
  crédito de contenido. Hice un sondeo con la definición de spec 05 §2 (eventos, `ALL`, sin tocar el repo) y queda cuarta:

  | Página | Removal effect | `content_share` | Sesiones | Efecto por cada 1000 sesiones |
  |---|---|---|---|---|
  | Detalle | 0.575 | 0.313 | 3666 | 0.157 |
  | Inicio eventos | 0.197 | 0.107 | 2445 | 0.080 |
  | Resultados | 0.169 | 0.092 | 1854 | 0.091 |
  | **Guía de requisitos** | 0.155 | 0.084 | 707 | **0.219** |

  No es un error del cálculo: el removal effect crece con el tráfico, y por Detalle pasa casi la mitad de las sesiones. Por
  sesión que la visita, Guía sí es la primera. Opciones:
  - **(a)** agregar a `attribution` una columna de crédito por sesión (`removal_effect` ÷ % de sesiones que la visitan) y
    verificar el booster con ella;
  - **(b)** cambiar el generador para que Guía tenga mucho más tráfico (generador v5; cambian los datos y el golden de eventos);
  - **(c)** dejar la verificación solo en `p_goal` (JA-32) y corregir la spec.

  **Propuesta: (a).** Además de resolver la verdad plantada, separa "ayuda mucho porque pasan muchos" de "ayuda a quien pasa".
- **P2 · Cadena de una meta `return`.** La spec dice "por meta", pero volver no es una página. **Propuesta:** al terminar la sesión,
  el último paso va a un absorbente "volvió" o a `Exit site`, según si la sesión volvió. Sin corte en la meta ni en otros
  terminales y sin las sesiones censuradas. Quitar una página manda a `Exit site` a quien iba a ella.
- **P3 · Bootstrap.** Spec 05 §2 menciona dos métodos: Dirichlet por fila y por usuario. N06 ya acepta el segundo.
  **Propuesta:** solo por usuario, y borrar Dirichlet de la spec. Con el mínimo de 5000 sesiones corre en `ALL` de los 4
  journeys y en `visit_type = new` de eventos y guia. En las metas `return` la censura quita sesiones: corre solo en `ALL`, para
  `return_30d` de eventos (5256) y guia (5144) y `return_home_organic` de portada (5223).
- **P4 · Comportamiento en la ruta.** ¿Revisitas y ping-pong se cuentan en toda la sesión o solo en los pasos de la ruta?
  **Propuesta:** solo en los pasos que forman la ruta (en la primaria, el descubrimiento), con los nodos originales y sin el corte
  de `max_steps`. Contar toda la sesión metería las vueltas del formulario en rutas que llegan a él.
- **P5 · Terciles con pocas rutas.** En los sintéticos hay muy pocas rutas elegibles por meta en `ALL`: entre 1 (articulos) y
  unas 8 (eventos, primaria). **Propuesta:** `friction` nulo con menos de 3 elegibles, y sin bajar los mínimos de volumen para que
  "salga algo".
- **P6 · Reglas simples.** **Propuesta:** sobre los pasos antes de la meta (o toda la sesión, en `return`); `linear` reparte 1 entre
  las páginas **distintas** de la sesión; las versiones `_content` aplican la misma regla mirando solo páginas de contenido.
- **P7 · Ruta plantada en eventos.** El efecto plantado es "las sesiones que **empiezan** por Buscador › Resultados", pero
  `path_summary` tiene rutas exactas. **Propuesta:** verificar la fila exacta `Buscador › Resultados`, que alcanza en los 4 journeys
  según el mismo sondeo:

  | Journey | Ruta | Sesiones | Tasa | Base |
  |---|---|---|---|---|
  | eventos (primaria) | Buscador › Resultados | 480 | 0.2 % | 3.3 % |
  | portada (`return_30d`) | Portada › Ofertas | 564 | 17.6 % | 27.4 % |
  | articulos (`return_30d`) | Buscador › Resultados | 268 | 10.1 % | 27.8 % |
  | guia (`return_30d`) | Serie: Noticias | 758 | 5.8 % | 25.8 % |

- **P8 · Retornos (spec 05 §4).** La spec no define una tabla. **Propuesta:** ninguna nueva: la tasa de retorno por grupo es
  `base_rate` de la meta `return` en `path_summary`, con `visit_type` y `achieved_primary_goal` como grupos.

## Al cerrar la tanda

- Resumen en el PR de JA-40: verdad plantada, rutas mejores y peores por journey y acuerdo entre el crédito y las reglas simples.
- Proponer la tanda 06 (Reportes, spec 07).
