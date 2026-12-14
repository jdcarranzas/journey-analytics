# Tanda 04 · Friction II: Markov, red, scores y validación del score

**Objetivo de la tanda:** al cerrarla, `uv run ja run configs/<journey>.json` produce las tablas de
`docs/spec/04-friction.md` §7–§9 para los 4 journeys sintéticos:

- la cadena de Markov absorbente, de primer orden y con memoria (`markov_absorption`, `markov_path_states`);
- la red (columnas en `step_metrics` y `link_gaps`);
- los scores por paso y por sesión (`events_scored`, `session_scores`);
- su validación fuera de muestra (`intent_validation`).

La cadena se valida sola en cada corrida (`p_goal(Start)` = tasa observada, tolerancia 1e-9). Un verificador
independiente recalcula la absorción por eliminación directa en un grafo chico (spec 08 §4.3).

Orden obligatorio: JA-24a → JA-25 → JA-26 → JA-27 → JA-28 → JA-29 → JA-30 → JA-31 → JA-32.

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

## JA-24a · Generador v4: fricción con costo detectable en `portada` (T1)

**Como** desarrollador, **quiero** que la página plantada con costo en `portada` tenga un efecto claro, **para** que la verdad
plantada de Friction quede 80/80 sin tocar el motor ni sus umbrales.

**Criterios de aceptación**
- [x] El generador sube el costo plantado de "Comparador" en `portada` para que, tras volver atrás, se pierdan claramente más
      de 0.5 pasos (con margen: que el IC completo quede por debajo de −0.5).
- [x] `generator_version` = 4; cambian solo el parquet, `_truth.json` y el golden de `portada`. Los otros 3 journeys siguen
      `ALL IDENTICAL`.
- [x] `ja verify truth`: 80/80 `recovered`, 0 `weak`.
- [x] Ni el motor ni el mínimo de 0.5 pasos cambian.
- [x] Se marca la casilla pendiente de JA-20 en `tanda-03.md`, y la de JA-16a con la nota de T2.

**Spec:** 08 §2.1. **Depende de:** tanda 03.

---

## JA-25 · Cadena de Markov absorbente de primer orden (`markov_absorption`)

**Como** analista, **quiero** la probabilidad de terminar en cada desenlace desde cada página y los pasos esperados,
**para** saber qué páginas van de la mano con la meta y cuáles con la salida.

**Criterios de aceptación**
- [x] Estados transitorios `Start` + cada página. Absorbentes: la meta primaria (si hay), cada terminal de
      `other_terminals` y `Exit site`. Transiciones por máxima verosimilitud desde `runs`, con la regla de corte de D1.
- [x] En `step_metrics`: `p_goal` (nulo sin meta primaria), `p_other_terminal`, `p_exit` y `expected_steps` (incluye el
      paso actual). Las tres probabilidades suman 1 por página (test).
- [x] `markov_absorption` (detalle, por grupo): `state, terminal, prob, expected_steps`.
- [x] **Validación obligatoria en cada corrida:** `p_goal(Start)` = tasa observada de meta y pasos esperados desde
      `Start` = promedio observado, con tolerancia 1e-9 y antes de redondear. Si falla, la corrida falla con un mensaje
      que dice el grupo y los dos valores.
- [x] `expected_remaining_steps` (que quedó pendiente en JA-22) en `engagement_by_position` y `step_metrics`:
      `expected_steps − 1` de la página.
- [x] Test a mano: una cadena de 3 páginas con meta y salida, resuelta con la matriz fundamental.

**Spec:** 04 §7. **Depende de:** JA-24a.

---

## JA-26 · Markov con memoria (`markov_path_states`)

**Como** analista, **quiero** que la probabilidad de meta dependa también de la página previa, **para** separar "llegó a
Detalle desde el buscador" de "llegó a Detalle desde el comparador".

**Criterios de aceptación**
- [x] Estado = (página previa, página). Un par con menos de `min_path_visits` visitas usa (*, página): el **backoff**.
- [x] `markov_path_states` (detalle, por grupo): `prev_state, state, level (pair | backoff), pair_visits, p_goal,
      expected_steps`.
- [x] Validación: con todos los pares en `backoff`, el resultado es igual al de primer orden (test). Con los pares
      completos, `p_goal(Start)` = la misma tasa observada.
- [x] Test a mano: un par sobre el umbral y otro que cae en backoff.

**Spec:** 04 §7, 09 D17. **Depende de:** JA-25.

---

## JA-27 · Red de páginas (`step_metrics` · red)

**Como** analista, **quiero** saber qué páginas son centrales en la navegación y cómo se agrupan, **para** leer la
estructura del sitio más allá de los pares sueltos.

**Criterios de aceptación**
- [ ] Grafo dirigido, ponderado por transiciones, solo con aristas de ≥ `min_edge_transitions` (desde `edges`).
- [ ] En `step_metrics`: `pagerank`, `betweenness`, `in_strength`, `out_strength`, `in_degree`, `out_degree` y
      `community` (networkx; algoritmo y etiquetado según D5: `greedy_modularity_communities`).
- [ ] Pares recíprocos (A → B y B → A sobre el umbral), en la forma de D6 (`is_reciprocal` en `edges`).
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
- [ ] `link_reading` = `possible_missing_link` / `linked` / `weak_association`, con los umbrales de D4 (opción de config con esos defaults).
- [ ] Pares no ordenados (`a` < `b` por nombre), solo de páginas de contenido.
- [ ] Test a mano: un par que siempre se visita junto con un desvío (sale `possible_missing_link`) y otro enlazado.
- [ ] Texto del hallazgo en inglés y como asociación ("visited together, rarely one right after the other").

**Spec:** 04 §8. **Depende de:** JA-27.

---

## JA-29 · Scores por paso (`events_scored`)

**Como** analista o modelo aguas abajo, **quiero** un score por paso, **para** marcar en qué momento de la sesión sube la
intención, el riesgo de salida o el de fricción.

**Criterios de aceptación**
- [ ] `events_scored` (detalle, una fila por paso de la ventana; sin grupos: los modelos son los de `ALL`, ver D7).
- [ ] Scores:
  - `intent_score` (= `intent_score_path`, del Markov con memoria), `intent_score_page` (primer orden) e
    `intent_path_level` (`pair` / `backoff`);
  - `high_intent_flag` (`intent_score` ≥ 2 × la tasa base de meta);
  - `drop_off_risk` (D8);
  - `friction_risk` y `friction_risk_band` (D3);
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
      test_sessions, cutoff, auc_in_sample, auc_out_of_sample`, con los `scope` de D2: `first_step`, `pre_funnel` (principal)
      y `pre_goal` (de referencia, con `note` que advierte que incluye pasos del embudo).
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
- [ ] Verdad plantada según D9.
- [ ] `just regression` corre `verify markov` en los 4 journeys; `harness/README.md` y spec 08 §2.1 y §4 lo dicen.

**Spec:** 08 §2.1, §4. **Depende de:** JA-31.

---

## Decisiones de la revisión (2026-12-14)

- **T1 · Costo de `portada`.** Opción (a): se refuerza el efecto plantado en JA-24a. El motor y el mínimo de 0.5 pasos no cambian.
- **T2 · Guia, 2026-07-17.** Se deja: es azar real del generador. Se marca la casilla de JA-16a con esa nota. No se cambia la
  semilla para esconderlo.
- **D1 · Corte de la sesión.** Se acepta: cada sesión se corta en su **primer** estado absorbente, y la tasa observada de la
  validación cuenta las sesiones cuyo primer terminal es la meta. El PR reporta la diferencia con `achieved_primary_goal`.
- **D2 · `scope` de `intent_validation`.** Cambia la propuesta: `max_intent_pre_goal` incluye los pasos del embudo (p. ej. el
  paso 1 del formulario), que casi garantizan la meta, y eso inflaría el AUC sin decir nada del descubrimiento. Los `scope` son:
  - `first_step`: score del primer paso;
  - `pre_funnel` (**principal**): `max_intent_pre_funnel`, el máximo antes del primer paso estructural;
  - `pre_goal`: de referencia, con una nota que lo advierte.

  Los tres para los modelos `page` y `path`.
- **D3 · `friction_risk`.** Se acepta: P(siguiente movimiento es backtrack | página previa, página) con el backoff de
  `min_path_visits`; la página típica de la banda es `base_friction` de JA-19.
- **D4 · `link_reading`.** Se aceptan los umbrales propuestos (lift ≥ 2, `direct_share` < 0.10 y `sessions_both` ≥
  `min_page_sessions` → `possible_missing_link`; `direct_share` ≥ 0.30 → `linked`; si no, `weak_association`), como opción
  de config con esos defaults.
- **D5 · Comunidades.** Cambia la propuesta: `greedy_modularity_communities` (determinista sin semilla) en vez de Louvain. Con
  ~30 páginas la diferencia de calidad es mínima, y evita depender de la semilla y del orden interno de networkx entre
  plataformas (recordar el caso de `log2` entre Windows y Linux en JA-14). Comunidades numeradas por su página de menor nombre.
- **D6 · Pares recíprocos.** Se acepta `is_reciprocal` en `edges`.
- **D7 · Modelos de los scores.** Se acepta: los scores por paso y por sesión usan los modelos de `ALL`.
- **D8 · `drop_off_risk`.** Se acepta: probabilidad del siguiente movimiento a `Exit site`, con el mismo backoff.
- **D9 · Verdad plantada de Markov.** Se acepta: `goal_booster` entra en `ja verify truth` en esta tanda (`p_goal` de "Guía de
  requisitos" es el mayor entre las páginas de contenido de `eventos` en `ALL`); el crédito de contenido se verifica en Paths.

## Al cerrar la tanda

- Resumen en el PR de JA-32: validación de la cadena por journey, AUC fuera de muestra por modelo y verdad plantada.
- Proponer la tanda 05 (Paths, spec 05).
