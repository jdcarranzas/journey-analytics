# 04 · Friction: ¿hasta dónde llega la gente y dónde se atasca?

Todo se calcula sobre `runs` y `sessions` de la ventana, para `ALL` y por segmento. La tabla principal es `step_metrics`
(una fila por página × grupo).

## 1. Profundidad

| Métrica | Definición | Dónde |
|---|---|---|
| Profundidad | `n_steps` de la sesión | `sessions.n_steps` |
| Supervivencia S(k) | % de sesiones con al menos k pasos (S(1) = 100 %) | `engagement_depth.reach_steps` |
| Supervivencia de páginas distintas | % con al menos k páginas distintas | `engagement_depth.reach_distinct_pages` |
| Se van tras la primera página | 100 % − S(2) | KPI |

Precisiones de implementación (JA-17):

- **Universo:** las sesiones **del journey** en la ventana (`sessions`, como los perfiles de Explore) y sus `runs`.
- **Tasas como fracción (0–1)** en todas las tablas de Friction (spec 04 dice "%" como concepto).
- **Grupos** (`ja.friction.groups`, un solo helper para toda la etapa): `ALL` y un grupo por valor de cada segmento de
  `segments_all` (en el orden de la config, valores en orden alfabético), con el valor de la sesión del Builder
  (`unknown` y `Other` son grupos).
- **`segment_coverage`:** una fila por análisis × grupo. Un grupo con menos de `min_segment_sessions` sesiones no corre
  **ningún** análisis de Friction (`skipped`, con el motivo); `ALL` corre siempre. Las configs sintéticas fijan 300
  (D5 de la tanda 03); el default sigue en 1000.
- **`engagement_depth`:** `journey_id, segment, segment_value, k, sessions, sessions_reaching, reach_steps,
  reach_distinct_pages, left_after_first_page`, con k = 1…`engagement.max_position`. `left_after_first_page` = 1 − S(2)
  es el KPI; se repite en las filas del grupo para leerlo sin pivotear.

### 1.1 El resultado (`outcome_summary`, una fila por grupo)

KPI común de la página de Friction (spec 07 §4.1). `journey_id, segment, segment_value, sessions, goal_sessions,
goal_rate, goal_ci_low, goal_ci_high, multipage_sessions, multipage_rate, multipage_ci_low, multipage_ci_high`.
`goal_*` = sesiones con `achieved_primary_goal` (nulas sin meta primaria); `multipage_*` = sesiones con 2 o más pasos
(`multipage_rate` = S(2)). Intervalos de Wilson 95 %, redondeados a 10 decimales. Tabla core; registra
`outcome_summary` en `segment_coverage`.

## 2. Actividad por página (`step_metrics`)

`sessions` (sesiones que la visitan), `visits` (pasos en ella), `entries`, `entry_share`, `session_reach`, `exit_rate` (% de
visitas que terminan la sesión ahí), `to_other_terminal_rate`, `revisit_rate`, `pingpong_rate`, `p50_secs` (mediana de tiempo en
página).

Denominadores (JA-18). Tabla core, una fila por página × grupo, con `is_structural` (la página está en `structural_nodes`):

| Columna | Numerador | Denominador |
|---|---|---|
| `sessions` | sesiones del grupo con algún paso en la página | — |
| `visits` | pasos (`runs`) en la página | — |
| `entries` | sesiones cuyo primer paso (`run_idx = 1`) es la página | — |
| `entry_share` | `entries` | sesiones del grupo |
| `session_reach` | `sessions` | sesiones del grupo |
| `exit_rate` | visitas que son el último paso de la sesión (`is_exit_run`) | `visits` |
| `to_other_terminal_rate` | visitas cuyo paso siguiente es un nodo de `other_terminals` | `visits` |
| `revisit_rate` | visitas con `is_revisit` | `visits` |
| `pingpong_rate` | visitas con `is_pingpong` | `visits` |
| `p50_secs` | mediana de `dwell_run` (suma de `secs_to_next` del paso) | visitas con paso siguiente y `dwell_run` no nulo |

El último paso de la sesión no tiene tiempo medido (no hay hit siguiente), así que no entra en `p50_secs`; una página
donde todas las visitas son salida queda con `p50_secs` nulo.

## 3. Fricción: volver en vez de avanzar

Una **llegada** (`arrivals`) es una visita a la página que viene **desde otra página** (no es el primer paso). Tras llegar pueden
pasar tres cosas, que suman 100 %:

| Resultado | Métrica |
|---|---|
| Va a una página ya vista en la sesión | **friction_score**, que se divide en `bounce_back_rate` (vuelve exactamente a la página de origen) y `other_backtrack_rate` |
| Termina la sesión | `exit_after_arrival_rate` |
| Va a una página nueva | `forward_rate` |

- **friction_score** = de quienes llegan desde otra página, % cuyo siguiente movimiento va a una página ya vista. Intervalo de
  **Wilson** 95 %: `friction_ci_low`, `friction_ci_high`. Mide **cuánto se vuelve**, no si la página es un problema.
- `quick_bounce_rate`: % de llegadas que vuelven al origen en menos de 10 s.
- **Referencia** (`base_friction`, `base_quick_bounce`, `base_exit_after_arrival`): las mismas tasas para la página de contenido
  típica = todas las páginas de contenido juntas (sin estructurales).
- `friction_tier`: `above` / `below` si todo el intervalo está por encima / debajo de la referencia; si no, `typical`.
- **Lift de rebote** por par (origen A → página B), en `friction_pairs`: `bounce_lift = bounce_back_rate / p_back_baseline`, con
  `p_back_baseline` = probabilidad de ir a A desde B entre las visitas a B que **llegaron desde otro origen distinto de A**
  (la base con todas las visitas incluye los propios rebotes y los subestima). ~1 = normal; ≫1 = rebote real.
- `is_structural`: la página es paso obligatorio; se lee con el embudo, no como fricción.

Precisiones de implementación (JA-19):

- Todo se mide sobre `runs` (pasos colapsados): una llegada es un paso con `run_idx > 1` y su origen es `prev_run_state`.
  "Página ya vista" = `is_revisit` del paso siguiente; "vuelve al origen" = `is_pingpong` del paso siguiente.
- `quick_bounce_rate`: el rebote al origen empieza menos de 10 s después de empezar la llegada (`run_start_ts`).
- La referencia junta las **llegadas** a todas las páginas de contenido (cada llegada pesa igual), con el mismo grupo.
- `friction_pairs`: `journey_id, segment, segment_value, from_state, state, arrivals, bounces, bounce_back_rate,
  baseline_arrivals, p_back_baseline, bounce_lift`, un par por cada (origen, página) con llegadas. `p_back_baseline`
  es nulo si no hay llegadas desde otro origen y `bounce_lift` es nulo si `p_back_baseline` es 0 o nulo. Sin filtro de
  volumen: el lector filtra por `arrivals`.

### 3.1 ¿Volver cuesta algo?

Para cada página de contenido, entre las llegadas que **siguen explorando contenido** (se excluyen salidas y pasos estructurales
en ambos grupos), se comparan dos grupos: las que vuelven atrás y las que avanzan a contenido nuevo.

| Métrica | Definición |
|---|---|
| `friction_cost_pts` | Con meta: tasa de meta tras volver − tasa tras avanzar, en puntos (con intervalo). Negativo = volver va con menos meta |
| `friction_cost_steps` | Todos: pasos restantes tras volver − tras avanzar (con intervalo). Negativo = la sesión termina antes |
| `goal_rate_backtracked`, `goal_rate_content`, `remaining_steps_backtracked`, `remaining_steps_content` | Los componentes |

**Significancia.** Decidido: diferencia de proporciones con IC de Newcombe (Wilson) para puntos y
Welch para pasos; significativo si el IC 95 % excluye 0.

### 3.2 Lectura (`friction_reading`)

| Valor | Etiqueta | Regla |
|---|---|---|
| `friction` | Posible fricción | `friction_tier = above` **y** costo significativo de al menos 2 pts o 0.5 pasos |
| `friction_small` | Costo pequeño | Costo significativo menor que eso |
| `navigation` | Explorando | Vuelve más de lo normal, sin costo medible |
| `typical` / `low` | Normal / Bajo | `friction_tier` = typical / below |
| `structural` | Paso obligatorio | `is_structural` |
| `insufficient` | Datos insuficientes | < `min_page_sessions` en alguno de los dos grupos |

Etiquetas cortas para "dónde se atasca la gente": **Posible fricción**, **Se van al llegar** (alta `exit_after_arrival_rate`),
**Rebote rápido** y **Debajo de lo esperado** (engagement `below`).

Precisiones de implementación (JA-20):

- **Los dos grupos** son llegadas a la página cuyo paso siguiente existe y no es estructural: `backtracked` (va a una
  página ya vista) y `content` (va a una página nueva). `backtracked_sessions` / `content_sessions` cuentan sus
  sesiones; `insufficient` usa esos conteos contra `min_page_sessions`.
- **Pasos restantes** = `n_steps − run_idx` de la llegada. **Meta tras la llegada** = `outcome__<meta primaria>__step >
  run_idx`; las llegadas con la meta ya alcanzada no entran en ninguno de los dos grupos (solo con meta).
- `friction_cost_pts` va en puntos (×100) con `friction_cost_pts_ci_low/high` (Newcombe, `ja.stats.newcombe_diff`);
  `friction_cost_steps` con `friction_cost_steps_ci_low/high` (Welch, `ja.stats.welch_diff`). Sin meta primaria, las
  columnas de meta quedan nulas.
- **Costo** = diferencia significativa **negativa** (todo el IC bajo 0). Si volver va con **más** meta, no es costo.
- **Orden de la lectura:** `structural` → `low` / `typical` según `friction_tier` → (solo `above`) `insufficient` →
  `friction` (costo de al menos 2 pts o 0.5 pasos) → `friction_small` (costo menor) → `navigation` (sin costo).
- **Etiquetas cortas** (D1 de la tanda 03), solo en páginas de contenido: `leave_on_arrival` (todo el intervalo de Wilson
  de `exit_after_arrival_rate` sobre `base_exit_after_arrival`) y `quick_bounce_back` (ídem con `quick_bounce_rate` y
  `base_quick_bounce`). Textos para el lector: **Possible friction**, **Leave on arrival**, **Quick bounce back**.

### 3.3 Fricción por sesión y loops

- `session_friction_score` = backtracks ÷ llegadas en toda la sesión (vacío en sesiones de un paso). `pre_goal_friction_score`:
  lo mismo antes de la meta.
- % de sesiones multipágina con al menos un ir y volver.
- **Loops** (`loops`): patrones A → B → A más comunes: `returns_to` (A), `via` (B), `loops`, `sessions`, `share_of_sessions`.
  Si la página del medio es estructural, apunta a fricción de acceso.

Precisiones de implementación (JA-21):

- **`session_friction`** (detalle, una fila por sesión de la ventana; sin grupos, porque la sesión ya tiene sus
  segmentos): `journey_id, user_id, session_id, arrivals, backtracks, session_friction_score, pre_goal_arrivals,
  pre_goal_backtracks, pre_goal_friction_score, has_pingpong`. Llegadas y backtracks como en §3. "Antes de la meta" =
  llegadas con `run_idx` < `outcome__<meta primaria>__step`; si la sesión no llega a la meta, toda la sesión. Sin meta
  primaria, las columnas `pre_goal_*` son nulas. La tanda 04 (`session_scores`) reusa estas columnas.
- **% de sesiones multipágina con ida y vuelta** (A → B → A, `is_pingpong`), por grupo: columnas `multipage_sessions` y
  `pingpong_session_share` de `engagement_depth` (KPI del grupo, como `left_after_first_page`).
- **`loops`** (detalle, por grupo): `returns_to, via, via_is_structural, loops, sessions, share_of_sessions`. Cada paso
  con `is_pingpong` es un loop (`returns_to` = el paso, `via` = el anterior). Orden: `loops`, `sessions` (desc),
  `returns_to`, `via`.

## 4. ¿Qué páginas hacen que la gente siga? (engagement)

El abandono es mucho mayor en los primeros pasos, así que cada página se compara con la página promedio **en el mismo paso**
(estandarización indirecta). Tabla `engagement_by_position` (`state, position, visits, continuation_rate, base_continuation_rate,
continuation_vs_base_pts, expected_continuations, avg_remaining_steps, low_confidence`), posiciones 1…`max_position`.

- `continuation_rate`: de las visitas a la página en el paso k, % seguidas de otro paso.
- **`engagement_index`** = Σₖ continuaciones observadas ÷ Σₖ (visitasₖ × tasa base del paso k). > 1 = la gente sigue más que tras
  la página promedio. Intervalo (decidido: intervalo de Poisson exacto sobre las observadas, dividido por las esperadas).
- `engagement_reading`: `above` / `below` si todo el intervalo está por encima / debajo de 1; si no `typical`.
- `expected_remaining_steps` (del Markov) y `avg_remaining_steps` (observado).

Precisiones de implementación (JA-22):

- **Posición = `run_idx`** (pasos colapsados). La tasa base de cada posición junta **todas** las páginas en esa posición
  (también los nodos de inicio). `continuation_vs_base_pts` va en puntos (×100). `engagement_by_position` lleva
  `journey_id, segment, segment_value` al frente.
- **Índice:** suma todas las celdas de la página en 1…`max_position`, también las `low_confidence` (el IC de Poisson ya
  refleja el tamaño). IC: `ja.stats.poisson_ci` (Garwood) sobre las continuaciones observadas, dividido por las esperadas.
- **En `step_metrics`:** `observed_continuations`, `expected_continuations`, `engagement_index`, `engagement_ci_low`,
  `engagement_ci_high`, `engagement_reading`, `below_expected` (etiqueta corta **Below expected**, D1) y
  `avg_remaining_steps` (promedio ponderado por visitas de las celdas). Sin `include_start_nodes`, los nodos de
  `sessions.start_at` quedan con estas columnas nulas.
- `expected_remaining_steps` (JA-25) = `expected_steps − 1` de la página (§7), en `step_metrics` y repetido en cada posición
  de `engagement_by_position`. No depende de la posición. No cuenta la visita al terminal ni lo que pasa después, así que
  en journeys con meta puede ser menor que `avg_remaining_steps`, que cuenta todos los pasos de la sesión.

## 5. ¿A dónde va la gente después? (`edges`)

`edges`: `src, dst, transitions, sessions, prob` (de los movimientos que salen de `src`, % que van a `dst`).
Por página: `next_step_entropy` (bits), `next_step_choices` = 2^entropía (número equivalente de opciones), `top_next_state`,
`top_next_share`. En journeys de engagement: a dónde va la gente después del nodo de inicio.

Precisiones de implementación (JA-23): `edges` lleva `journey_id, segment, segment_value` al frente y se calcula por grupo
sobre `runs`. Un movimiento es un par de pasos seguidos; **la salida no es un movimiento**, así que `prob` reparte solo
los movimientos a otra página (la salida está en `exit_rate`). Una página sin movimientos de salida (todas sus visitas
terminan la sesión) queda con `next_step_*` y `top_next_*` nulos. Desempate de `top_next_state` por nombre.

## 6. Embudos (`funnel_summary`, solo journeys con meta)

`funnel, entry_node, complete_node, interrupt_node, sessions_entry, completed_rate, interrupt_next_rate,
completed_rate_if_interrupt, completed_rate_if_no_interrupt, sessions_completed_without_entry`. Las tasas se guardan como
fracción. `sessions_completed_without_entry` es una pregunta de tracking para los dueños de los datos.

Precisiones de implementación (JA-23): tabla core por grupo, solo en journeys con `funnels` (si no, no se escribe).
Todo se mide desde la **primera** entrada de la sesión: `completed_rate` = llega a `complete` en un paso posterior;
`interrupt_next_rate` = el paso **siguiente** a la entrada es `interrupt` (nulo sin `interrupt`), y las dos tasas
condicionadas separan `completed_rate` por eso. `sessions_completed_without_entry` = sesiones que llegan a `complete`
sin haber pasado antes por `entry`.

## 7. Cadena de Markov absorbente

- **Estados transitorios:** `Start` + cada página. **Absorbentes:** meta primaria (si hay), cada terminal de `other_terminals`,
  `Exit site`.
- Transiciones estimadas de `runs` (máxima verosimilitud). El último paso de una sesión que no llegó a un terminal va a `Exit site`.
- Por página: `p_goal`, `p_other_terminal`, `p_exit` (probabilidades de absorción) y `expected_steps` (pasos hasta terminar,
  incluyendo el actual; filas de la matriz fundamental). Detalle por terminal en `markov_absorption` (`state, terminal, prob,
  expected_steps`).
- **Validación obligatoria:** `p_goal(Start)` = tasa observada de meta (y pasos esperados desde Start = promedio observado) con
  tolerancia 1e-9. Si falla, la corrida falla.
- **Con memoria (path-aware):** estado = (página previa, página). Si el par tiene menos de `min_path_visits` visitas, usa
  (*, página) (**backoff**). Tabla `markov_path_states`: `prev_state, state, level (pair | backoff), pair_visits, p_goal,
  expected_steps`.
- Se omite en grupos con menos de `min_segment_sessions` (registrado en `segment_coverage`).

Precisiones de implementación (JA-25, `ja.friction.markov`):

- **Corte (D1 de la tanda 04):** cada sesión se corta en su **primer** estado absorbente; lo que sigue no entra en la cadena.
  La "tasa observada de meta" de la validación es el % de sesiones cuyo primer terminal es la meta. Puede ser menor que
  `achieved_primary_goal`, que también cuenta a quien pasa por otro terminal y después llega.
- **`expected_steps`** = suma de la fila de la matriz fundamental: visitas a páginas transitorias hasta terminar, incluida la
  actual. La visita al terminal no cuenta y `Start` tampoco, así que desde `Start` es el promedio de pasos antes del
  absorbente.
- **`markov_absorption`:** una fila por estado transitorio × terminal, por grupo. `terminal` es la etiqueta de la config (la
  de la meta, la de `other_terminals` o `Exit site`).
- **En `step_metrics`:** las páginas absorbentes tienen probabilidad 1 en su terminal y `expected_steps` nulo (ahí termina la
  cadena). Una página que solo aparece después del corte queda con las columnas nulas.
- Si la validación falla, la corrida falla con el grupo y los dos valores (`ja run` sale con código 3).
- **Con memoria (JA-26, `ja.friction.markov_path`):** (*, página) se estima con **todas** las visitas a la página, vengan de
  donde vengan, no solo con las de los pares chicos (que pueden ser 2 o 3). Mismo corte y mismos absorbentes. Con todos los
  pares en `backoff` da la cadena de primer orden y con todos completos da la tasa observada (test); en el medio,
  `p_goal(Start)` se acerca a la observada pero no es igual, así que la corrida no lo exige.
- **`markov_path_states`:** una fila por par observado antes del corte (`prev_state` = `Start` en el primer paso), por
  grupo, con el valor que le toca. `pair_visits` son las visitas del par, también en `backoff`.
- La eliminación es elemento a elemento (`ja.stats.absorption`), sin BLAS, para dar lo mismo en Windows y Linux.

## 8. Red (`step_metrics` + detalle)

Grafo dirigido ponderado por transiciones (aristas con ≥ `min_edge_transitions`): `pagerank`, `betweenness`, `in_strength`,
`out_strength`, `in_degree`, `out_degree`, `community` (detección de comunidades determinista, **numeradas por nombre de
página**), pares recíprocos.

Precisiones de implementación (JA-27, `ja.friction.network`):

- `pagerank` va ponderado por transiciones (amortiguación 0.85). `betweenness` es normalizada y cuenta saltos, sin peso.
  `in_strength` / `out_strength` suman transiciones e `in_degree` / `out_degree` cuentan páginas, solo con las aristas
  del grafo.
- **`community`:** `greedy_modularity_communities` (D5 de la tanda 04), ponderada y sin azar. Se numeran desde 1 por su
  página de menor nombre: el número no significa nada más que "mismo grupo".
- Una página sin aristas sobre el umbral queda con las columnas de red nulas.
- **Pares recíprocos:** `is_reciprocal` en `edges` (D6): A → B y B → A tienen las dos al menos `min_edge_transitions`.

**Huecos de enlace** (`link_gaps`): pares de páginas que se visitan en la misma sesión pero rara vez una justo después de la otra:
`a, b, sessions_a, sessions_b, sessions_both, co_visit_lift (P(ambas) / P(a)·P(b)), sessions_direct, direct_share, detour_sessions,
link_reading (possible_missing_link | linked | weak_association)`.

| `link_reading` | Regla (umbrales de `thresholds`, D4 de la tanda 04) | Texto para el lector |
|---|---|---|
| `possible_missing_link` | `co_visit_lift` ≥ `link_min_lift` (2), `direct_share` < `link_missing_max_share` (0.10) y `sessions_both` ≥ `min_page_sessions` | Visited together, rarely one right after the other |
| `linked` | `direct_share` ≥ `link_linked_min_share` (0.30) | Often visited one right after the other |
| `weak_association` | El resto | No clear pattern |

Precisiones de implementación (JA-28, `ja.friction.link_gaps`):

- Una fila por par sin orden (`a` < `b`) que coincide en alguna sesión del grupo. Las probabilidades son sobre las sesiones
  del grupo.
- Solo páginas de contenido: sin nodos estructurales, sin `_MISSING` y sin la etiqueta del resto del tope, que no son
  páginas que se puedan enlazar.
- `sessions_direct` cuenta las sesiones con al menos un movimiento entre las dos, en cualquier sentido, y `detour_sessions`
  = `sessions_both − sessions_direct`.
- Es una asociación: dice dónde mirar, no que el enlace falte ni que agregarlo cambie algo.

## 9. Scores por paso y por sesión

`events_scored` (uno por paso) y `session_scores` (uno por sesión), para dashboards y modelos.

| Score | Definición |
|---|---|
| `intent_score` | Journeys con meta: probabilidad de llegar a la meta desde este paso dado página **y** página previa (= `intent_score_path`; `intent_score_page` usa solo la página; `intent_path_level` = pair/backoff) |
| `high_intent_flag` | `intent_score` ≥ 2 × tasa base de meta |
| `drop_off_risk` | Probabilidad de salir del sitio desde este paso |
| `friction_risk` | Probabilidad de que el siguiente movimiento sea backtrack, dado de dónde viene |
| `friction_risk_band` | Low (< 0.8 × página típica) · Medium · High (> 1.2 ×) |
| `engagement_score` | Todos: pasos adicionales esperados desde este paso |
| `continuation_prob` | Probabilidad de otro paso para esta página en esta posición |
| Banderas | `is_revisit, is_bounce_back, is_backtrack_next, is_goal_step, is_structural, after_goal, before_funnel, step_position` |

`session_scores`: `n_steps, distinct_pages, achieved, max_intent_pre_goal, high_intent_session, max_intent_discovery (+ página),
max_intent_pre_funnel (+ página), avg_drop_off_risk_pre_goal, arrivals, session_friction_score, arrivals_pre_goal,
max_engagement_score`.

Precisiones de implementación de `session_scores` (JA-30, `ja.friction.session_scores`): tabla del contrato, una fila por
sesión de la ventana, con `session_start` y una columna por segmento. Se arma desde `events_scored`, así que los modelos son
los de `ALL`.

| Corte | Pasos que entran | Columnas |
|---|---|---|
| Pre-meta | Antes del primer paso de la meta; toda la sesión si no llega (como `session_friction`) | `max_intent_pre_goal`, `high_intent_session`, `avg_drop_off_risk_pre_goal`, `arrivals_pre_goal` |
| Descubrimiento | Los pre-meta en páginas de contenido (no estructurales), también los posteriores a entrar al embudo | `max_intent_discovery`, `max_intent_discovery_page` |
| Antes del embudo | Antes del primer paso estructural (`before_funnel`) | `max_intent_pre_funnel`, `max_intent_pre_funnel_page` |

- `achieved` = `achieved_primary_goal`. `high_intent_session` = algún paso pre-meta con `high_intent_flag`; incluye los del
  embudo.
- En un empate, la página es la primera que se visitó.
- `arrivals`, `session_friction_score` y `arrivals_pre_goal` son las columnas de `session_friction`.
- `max_engagement_score` mira todos los pasos. Un corte sin pasos (p. ej. una sesión que entra por el formulario no tiene
  pasos antes del embudo) queda nulo, y sin meta primaria también todos los cortes.

En journeys sin meta las columnas de intención quedan vacías y `engagement_score` es el principal.

Precisiones de implementación de `events_scored` (JA-29, `ja.friction.scores`):

- **Forma:** tabla del contrato (07 §1.2), una fila por paso de la ventana: `journey_id, user_id, session_id, run_start_ts,
  state, prev_state, step_position` (= `run_idx`), los scores, las banderas y una columna por segmento de la sesión. Sin
  grupos: los modelos son los de `ALL` (D7 de la tanda 04), para que un score sea comparable entre sesiones.
- **`intent_score`** es `intent_score_path`: no se guarda dos veces. En el paso de la meta vale 1 y en otro terminal, 0
  (`intent_path_level` nulo). Un par que no se observó antes del corte usa el backoff de la página. En los pasos con
  `after_goal` el valor es el de la página como si la sesión siguiera antes de la meta: se filtra con la bandera.
- **`high_intent_flag`:** la tasa base es la observada en `ALL` (la de la validación de §7).
- **`drop_off_risk` (D8) y `friction_risk` (D3)** se miden sobre **todas** las visitas, también después del corte, con el
  backoff de `min_path_visits`. `friction_risk` usa las llegadas: en el primer paso es 0, porque no hay a dónde volver.
- **`friction_risk_band`:** la página típica es `base_friction` de `ALL`.
- **`engagement_score`** = `expected_steps − 1` del Markov con memoria; nulo en los terminales.
- **`continuation_prob`:** nulo en posiciones mayores que `engagement.max_position`.
- **Banderas:** `is_bounce_back` = este paso vuelve a la página de hace dos pasos (`is_pingpong`); `is_backtrack_next` = el
  paso siguiente va a una página ya vista; `after_goal` = después del primer paso de la meta; `before_funnel` = antes del
  primer paso estructural (toda la sesión si no hay ninguno). Sin meta primaria, `is_goal_step`, `after_goal` y
  `before_funnel` son nulas.

### 9.1 Validación del score (`intent_validation`)

AUC del score para separar sesiones que llegan a la meta, **fuera de muestra**: el modelo se ajusta con sesiones anteriores a un
corte (`cutoff`) y se evalúa en las posteriores. AUC exacto desde conteos (Mann-Whitney con rango promedio para empates).
Columnas: `scope, model (page | path), train_sessions, test_sessions, cutoff, auc_in_sample, auc_out_of_sample, note`.
(decidido: últimos 20 % de días de la ventana).

Precisiones de implementación (JA-31, `ja.friction.validation`):

- **`cutoff`** = inicio del último 20 % de días de la ventana, hacia arriba (90 días → 18). Todo lo que usa el score (los dos
  Markov) se ajusta **solo** con las sesiones que empiezan antes; las columnas "dentro de muestra" evalúan esas mismas sesiones.
- **`scope` (D2 de la tanda 04):** un score por sesión, siempre con pasos anteriores a la meta.

  | `scope` | Score de la sesión |
  |---|---|
  | `first_step` | El del primer paso |
  | `pre_funnel` (**principal**) | El máximo antes del primer paso estructural |
  | `pre_goal` (referencia) | El máximo antes de la meta; incluye los pasos del embudo, que casi la garantizan |

- `train_sessions` / `test_sessions` cuentan las sesiones con score en ese `scope`: una que entra por el formulario no tiene
  pasos antes del embudo y no entra en `pre_funnel`.
- `note` dice cuál es el principal y advierte sobre `pre_goal`. Un AUC es nulo si en ese lado nadie llega a la meta o llegan
  todos. La tabla no se escribe sin meta primaria o si no hay sesiones antes del corte.
