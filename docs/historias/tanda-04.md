# Tanda 04 · Friction II: Markov, red, scores y validación del score

**Objetivo de la tanda:** al cerrarla, `uv run ja run configs/<journey>.json` produce las tablas de
`docs/spec/04-friction.md` §7–§9 para los 4 journeys sintéticos:

- la cadena de Markov absorbente, de primer orden y con memoria (`markov_absorption`, `markov_path_states`);
- la red (columnas en `step_metrics` y `link_gaps`);
- los scores por paso y por sesión (`events_scored`, `session_scores`);
- su validación fuera de muestra (`intent_validation`).

La cadena se valida sola en cada corrida (`p_goal(Start)` = tasa observada, tolerancia 1e-9). Un verificador
independiente recalcula la absorción por eliminación directa en un grafo chico (spec 08 §4.3).

Orden obligatorio: JA-25 → JA-26 → JA-27 → JA-28 → JA-29 → JA-30 → JA-31 → JA-32.

Reglas que valen para toda la tanda (las de la tanda 03 siguen):

- **Universo:** `runs` y `sessions` de la ventana. **Grupos:** `ja.friction.groups` (`ALL` + segmentos); los grupos
  con menos de `min_segment_sessions` se saltan y quedan en `segment_coverage`.
- **Golden:** cada historia cambia **solo** las tablas que agrega o las columnas nuevas de `step_metrics`; el resto
  sigue `ALL IDENTICAL`.
- **Floats:** los que salen de álgebra lineal (numpy), `log`, `exp` o scipy se redondean a 10 decimales antes de
  guardar. La validación de la cadena compara **antes** de redondear.
- **Determinismo:** las comunidades de la red con semilla fija (`rng_for(seed, "friction.network")`) y desempate por
  nombre de página (spec 08 §5).
- **Redacción:** un score alto "va de la mano con" llegar a la meta; nunca "hace que llegue".
- **Fuera de alcance:** el historial con merge por sesión de `events_scored` / `session_scores` (spec 07 §2, va con la
  tanda de salidas) y las páginas resumidas (tanda 06).

---

## JA-25 · Cadena de Markov absorbente de primer orden (`markov_absorption`)

**Como** analista, **quiero** la probabilidad de terminar en cada desenlace desde cada página y los pasos esperados,
**para** saber qué páginas van de la mano con la meta y cuáles con la salida.

**Criterios de aceptación**
- [ ] Estados transitorios `Start` + cada página. Absorbentes: la meta primaria (si hay), cada terminal de
      `other_terminals` y `Exit site`. Transiciones por máxima verosimilitud desde `runs`, con la regla de corte de P1.
- [ ] En `step_metrics`: `p_goal` (nulo sin meta primaria), `p_other_terminal`, `p_exit` y `expected_steps` (incluye el
      paso actual). Las tres probabilidades suman 1 por página (test).
- [ ] `markov_absorption` (detalle, por grupo): `state, terminal, prob, expected_steps`.
- [ ] **Validación obligatoria en cada corrida:** `p_goal(Start)` = tasa observada de meta y pasos esperados desde
      `Start` = promedio observado, con tolerancia 1e-9 y antes de redondear. Si falla, la corrida falla con un mensaje
      que dice el grupo y los dos valores.
- [ ] `expected_remaining_steps` (que quedó pendiente en JA-22) en `engagement_by_position` y `step_metrics`:
      `expected_steps − 1` de la página.
- [ ] Test a mano: una cadena de 3 páginas con meta y salida, resuelta con la matriz fundamental.

**Spec:** 04 §7. **Depende de:** tanda 03.

---

## JA-26 · Markov con memoria (`markov_path_states`)

**Como** analista, **quiero** que la probabilidad de meta dependa también de la página previa, **para** separar "llegó a
Detalle desde el buscador" de "llegó a Detalle desde el comparador".

**Criterios de aceptación**
- [ ] Estado = (página previa, página). Un par con menos de `min_path_visits` visitas usa (*, página): el **backoff**.
- [ ] `markov_path_states` (detalle, por grupo): `prev_state, state, level (pair | backoff), pair_visits, p_goal,
      expected_steps`.
- [ ] Validación: con todos los pares en `backoff`, el resultado es igual al de primer orden (test). Con los pares
      completos, `p_goal(Start)` = la misma tasa observada.
- [ ] Test a mano: un par sobre el umbral y otro que cae en backoff.

**Spec:** 04 §7, 09 D17. **Depende de:** JA-25.

---

## JA-27 · Red de páginas (`step_metrics` · red)

**Como** analista, **quiero** saber qué páginas son centrales en la navegación y cómo se agrupan, **para** leer la
estructura del sitio más allá de los pares sueltos.

**Criterios de aceptación**
- [ ] Grafo dirigido, ponderado por transiciones, solo con aristas de ≥ `min_edge_transitions` (desde `edges`).
- [ ] En `step_metrics`: `pagerank`, `betweenness`, `in_strength`, `out_strength`, `in_degree`, `out_degree` y
      `community` (networkx; algoritmo y etiquetado según P5).
- [ ] Pares recíprocos (A → B y B → A sobre el umbral), en la forma de P6.
- [ ] Determinismo: dos corridas dan las mismas comunidades, también si cambia el orden de las filas de `edges` (test).
- [ ] Test a mano: un grafo de 4 nodos con PageRank y betweenness calculados aparte.

**Spec:** 04 §8, 08 §5, 09 N01. **Depende de:** JA-26.

---

## JA-28 · Huecos de enlace (`link_gaps`)

**Como** analista, **quiero** los pares de páginas que se visitan en la misma sesión pero rara vez una justo después de la
otra, **para** proponer links que falten.

**Criterios de aceptación**
- [ ] `link_gaps` (detalle, por grupo): `a, b, sessions_a, sessions_b, sessions_both, co_visit_lift, sessions_direct,
      direct_share, detour_sessions, link_reading`. `co_visit_lift` = P(ambas) / (P(a)·P(b)).
- [ ] `link_reading` = `possible_missing_link` / `linked` / `weak_association`, con los umbrales de P4.
- [ ] Pares no ordenados (`a` < `b` por nombre), solo de páginas de contenido.
- [ ] Test a mano: un par que siempre se visita junto con un desvío (sale `possible_missing_link`) y otro enlazado.
- [ ] Texto del hallazgo en inglés y como asociación ("visited together, rarely one right after the other").

**Spec:** 04 §8. **Depende de:** JA-27.

---

## JA-29 · Scores por paso (`events_scored`)

**Como** analista o modelo aguas abajo, **quiero** un score por paso, **para** marcar en qué momento de la sesión sube la
intención, el riesgo de salida o el de fricción.

**Criterios de aceptación**
- [ ] `events_scored` (detalle, una fila por paso de la ventana; sin grupos: los modelos son los de `ALL`, ver P7).
- [ ] Scores:
  - `intent_score` (= `intent_score_path`, del Markov con memoria), `intent_score_page` (primer orden) e
    `intent_path_level` (`pair` / `backoff`);
  - `high_intent_flag` (`intent_score` ≥ 2 × la tasa base de meta);
  - `drop_off_risk` (P8);
  - `friction_risk` y `friction_risk_band` (P3);
  - `engagement_score` (pasos adicionales esperados = `expected_steps − 1`);
  - `continuation_prob` (de `engagement_by_position`, página × posición).
- [ ] Banderas: `is_revisit, is_bounce_back, is_backtrack_next, is_goal_step, is_structural, after_goal, before_funnel,
      step_position`.
- [ ] Sin meta primaria, las columnas de intención quedan nulas (test) y `engagement_score` es el principal.
- [ ] Test con 2 sesiones a mano.

**Spec:** 04 §9. **Depende de:** JA-28.

---

## JA-30 · Scores por sesión (`session_scores`)

**Como** analista, **quiero** un resumen por sesión, **para** separar sesiones de alta intención que no llegaron.

**Criterios de aceptación**
- [ ] `session_scores` (detalle, una fila por sesión de la ventana) con las columnas de spec 04 §9:
  - `n_steps`, `distinct_pages`, `achieved`, `max_intent_pre_goal`, `high_intent_session`;
  - `max_intent_discovery` y `max_intent_pre_funnel`, cada una con su página;
  - `avg_drop_off_risk_pre_goal`, `arrivals`, `session_friction_score`, `arrivals_pre_goal`, `max_engagement_score`.
- [ ] Reusa `session_friction` (JA-21) por la llave `user_id, session_id`: no recalcula llegadas ni fricción (test de
      igualdad).
- [ ] "Pre-meta", "descubrimiento" y "antes del embudo" se definen en la spec en este PR, con los mismos cortes que
      `session_friction` (pasos antes de la meta) y `before_funnel` (pasos antes de la primera entrada al embudo).
- [ ] Test a mano: una sesión que llega y otra que no.

**Spec:** 04 §9. **Depende de:** JA-29.

---

## JA-31 · Validación del score (`intent_validation`)

**Como** analista, **quiero** saber cuánto separa el score a las sesiones que llegan a la meta **fuera de muestra**,
**para** no confiar en un score que solo memoriza.

**Criterios de aceptación**
- [ ] `cutoff` = inicio del último 20 % de días de la ventana. Los modelos `page` y `path` se ajustan con las sesiones
      que empiezan antes del corte y se evalúan en las posteriores.
- [ ] AUC exacto desde conteos (`ja.stats.auc_from_counts`, Mann-Whitney con rango promedio para empates), dentro y
      fuera de muestra.
- [ ] `intent_validation` (core, solo journeys con meta primaria): `scope, model (page | path), train_sessions,
      test_sessions, cutoff, auc_in_sample, auc_out_of_sample`, con los `scope` de P2.
- [ ] Test a mano: un score perfecto da AUC 1 y uno constante da 0.5.
- [ ] En eventos, `auc_out_of_sample` del modelo `path` ≥ el del modelo `page` o el PR explica por qué no (D17 lo
      supone; se mide, no se asume).

**Spec:** 04 §9.1. **Depende de:** JA-30.

---

## JA-32 · Friction II en el harness: verificador del Markov y verdad plantada

**Como** desarrollador, **quiero** una segunda implementación de la absorción y que lo plantado se vea también en el
Markov, **para** confiar en los scores.

**Criterios de aceptación**
- [ ] `ja verify markov <dir>`: Python puro, sin numpy ni código de `ja.friction`. Reconstruye las transiciones de
      `ALL` desde `runs` y calcula la absorción por **eliminación directa de estados** (sin la matriz fundamental).
      Exige 0 diferencias (tolerancia 1e-9) contra `markov_absorption` en `ALL` (spec 08 §4.3).
- [ ] Tests que mutan una celda de `markov_absorption` y exigen que el verificador lo detecte.
- [ ] Verdad plantada según P9.
- [ ] `just regression` corre `verify markov` en los 4 journeys; `harness/README.md` y spec 08 §2.1 y §4 lo dicen.

**Spec:** 08 §2.1, §4. **Depende de:** JA-31.

---

## Pendientes de la tanda 03 (para decidir antes o durante la tanda)

- **T1 · Portada, página con costo** (JA-20, JA-24). Comparador sale `friction_small`: el costo es significativo pero
  chico (−0.37 pasos, IC −0.62 a −0.13, contra un mínimo de 0.5). Hoy el resultado es 79/80 `recovered` + 1 `weak`.
  Opciones:
  - **(a)** subir el efecto plantado en portada (generador v4; cambian los datos y el golden de portada);
  - **(b)** aceptar `friction_small` como la verdad de portada, cambiando el `expect` de `_truth.json`;
  - **(c)** revisar el mínimo de 0.5 pasos.

  **Propuesta: (a)**, como historia JA-24a antes de JA-25. La verdad plantada dice "Posible fricción" en los 4
  journeys, y el motor está bien.
- **T2 · Guia, 2026-07-17 inusual** (JA-16a). Es azar del generador (hits z 3.89) y ya estaba antes. **Propuesta:**
  dejarlo así y marcar la casilla con la nota. Cambiar la semilla movería todos los datos para esconder un caso real
  de azar.

## Preguntas para la revisión

- **P1 · Corte de la sesión en la cadena.** La meta y los terminales son absorbentes, pero en los datos una sesión puede
  seguir después de un terminal: en eventos, "Cuenta" → otra página, o la meta y luego "Portada general". **Propuesta:**
  - cortar cada sesión en el **primer** estado absorbente;
  - la "tasa observada de meta" de la validación = sesiones cuyo **primer** terminal es la meta.

  Así `p_goal(Start)` coincide por construcción con lo observado. En los sintéticos, debería ser casi igual a
  `achieved_primary_goal`, y el PR dirá la diferencia.
- **P2 · `scope` de `intent_validation`.** La spec no lo enumera. **Propuesta:**
  - `session`: el score de la sesión es `max_intent_pre_goal`;
  - `first_step`: el score del primer paso.

  Las dos, para los modelos `page` y `path`.
- **P3 · `friction_risk`.** "Dado de dónde viene" = P(el siguiente movimiento es backtrack | página previa, página),
  con el mismo backoff que el Markov con memoria (`min_path_visits`). **Propuesta** de "página típica" para la banda:
  `base_friction` de JA-19.
- **P4 · Umbrales de `link_reading`.** La spec dice "umbrales de la lectura" sin valores. **Propuesta:**
  - `possible_missing_link` si `co_visit_lift` ≥ 2, `direct_share` < 0.10 y `sessions_both` ≥ `min_page_sessions`;
  - `linked` si `direct_share` ≥ 0.30;
  - si no, `weak_association`.

  Los tres umbrales irían como opción de config con esos defaults.
- **P5 · Comunidades.** **Propuesta:** Louvain de networkx (`louvain_communities`, ponderado, `seed` de
  `rng_for(seed, "friction.network")`). Las comunidades se numeran por su página de menor nombre, para que la etiqueta
  no dependa del orden interno. Alternativa: `greedy_modularity_communities`, determinista sin semilla.
- **P6 · Pares recíprocos.** La spec no dice dónde van. **Propuesta:** columna booleana `is_reciprocal` en `edges`
  (las dos direcciones sobre el umbral), en vez de otra tabla.
- **P7 · Modelos de los scores.** `events_scored` y `session_scores` usan los modelos de `ALL`, no los de cada segmento:
  un score por paso tiene que ser comparable entre sesiones.
- **P8 · `drop_off_risk`.** "Probabilidad de salir del sitio desde este paso" puede ser:
  - la probabilidad del **siguiente** movimiento (P(siguiente = `Exit site` | página previa, página)); o
  - la absorción `p_exit` del Markov.

  **Propuesta:** la del siguiente movimiento, con el mismo backoff. `p_exit` ya está en `step_metrics`.
- **P9 · Verdad plantada de Markov.** El generador planta un "booster" de meta en eventos ("Guía de requisitos"
  duplica la probabilidad de llegar), pero la spec lo verifica en Paths ("mayor crédito de contenido").
  **Propuesta:** agregar `goal_booster` a `ja verify truth` también aquí, con `p_goal` de la página como el mayor
  entre las páginas de contenido de eventos en `ALL`, y dejar el crédito para Paths. ¿O se deja todo para la tanda de
  Paths?

## Al cerrar la tanda

- Resumen en el PR de JA-32: validación de la cadena por journey, AUC fuera de muestra por modelo y verdad plantada.
- Proponer la tanda 05 (Paths, spec 05).
