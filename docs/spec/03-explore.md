# 03 · Explore: ¿podemos confiar en los datos y quién visita?

Explore corre sobre los hits de la ventana (antes del Builder para los chequeos de fuente, y con las sesiones para los perfiles).
Su salida principal es la **data card** (`eda_data_card`), una fila por chequeo con estado.

## 1. Volumen diario (`eda_daily`)

Columnas: `date, hits, sessions, users, hits_per_session, sessions_expected, hits_expected, sessions_z, hits_z, is_missing,
is_anomalous`.

- **Nivel esperado:** el valor típico de ese día según los días cercanos y el día de la semana.
  Decidido: mediana de los mismos días de la semana en ±4 semanas, escalada por la mediana
  móvil de 7 días.
- **z robusto** = (observado − esperado) / (1.4826 · MAD de los residuos). **Día inusual** si |z| > 3.5.
- **Día faltante:** día sin datos dentro de la ventana.

Precisiones de implementación (JA-10):

- **`eda_base`** = hits limpios (`events`) de las visitas que **empiezan** dentro de la ventana, con las columnas de `events`
  + `date` (fecha del hit), `week` (lunes de esa semana) y `hour` (0–23). Incluye las visitas que no tocan un nodo de
  inicio: Explore mira todo el tráfico; los perfiles (§3) usan solo las sesiones del journey.
- **`eda_daily`** tiene una fila por día de la ventana y cuenta por **fecha del hit**: `hits` suma `eda_base`; `sessions` y
  `users` son los distintos con algún hit ese día (una visita que cruza la medianoche cuenta en los dos días).
- **Nivel esperado** de un día `d`, por separado para `sessions` y `hits`:
  `base` = mediana del valor en `d ± 7k` (k = 1…4, dentro de la ventana y con datos);
  `nivel(x)` = mediana móvil centrada de 7 días (solo días con datos);
  esperado = `base · nivel(d) / mediana(nivel de esos vecinos)`, o `base` si esa mediana es 0.
- **Casos de borde:**
  - Sin vecinos (ventana < 8 días): esperado y z nulos, no inusual.
  - Un día faltante no cuenta como vecino ni en la mediana móvil; tiene esperado, pero su z es nulo y no se marca como
    inusual (ya está marcado como faltante).
  - Con MAD = 0, un residuo distinto de 0 da z = ±inf (inusual).
- **`is_anomalous`** = |`sessions_z`| > 3.5 o |`hits_z`| > 3.5.

## 2. Chequeos de datos (`eda_data_card`)

Columnas: `section, check, value, unit, status, warn_at, fail_at, note`. Estados: `ok`, `warn`, `fail`, `info` (sin umbral).

| Chequeo | Qué mide | warn / fail |
|---|---|---|
| `null_user_pct`, `null_session_pct`, `null_timestamp_pct` | % de hits sin usuario, sesión o tiempo | 0.1 % / 1 % |
| `null_or_blank_state_pct` | % sin nombre de página | 1 % / 5 % |
| `null_<segmento>_pct` | % de hits sin valor del segmento (la sesión toma el primer valor no nulo) | info |
| `sessions_without_<segmento>_pct` | % de sesiones sin ningún valor del segmento (quedan `unknown`) | 1 % / 5 % |
| `unparseable_timestamp_pct` | Fechas ilegibles | 0.01 % / 0.5 % |
| `future_timestamp_pct` | Fechas posteriores a `run.now` | 0.0001 % / 0.01 % |
| `negative_dwell_pct` | Tiempo en página negativo | 0.01 % / 0.5 % |
| `null_dwell_pct`, `dwell_over_1_day_pct` | Sin tiempo reportado / más de un día | info |
| `state_with_whitespace_pct`, `states_with_case_variants` | Espacios sobrantes / variantes de mayúsculas | info |
| `identical_duplicate_rows_pct` | Filas idénticas | 0.1 % / 1 % |
| `same_second_same_state_rows_pct` | Mismo nodo en el mismo segundo (tag disparado dos veces) | 1 % / 5 % |
| `event_id_in_multiple_sessions_pct` | Un `event_id` en más de una sesión | 0.01 % / 0.5 % |
| `sessions_with_multiple_users_pct` | Un `session` con más de un usuario | 0.1 % / 1 % |
| `sessions_over_24h_pct` | Sesiones de más de 24 h (id reutilizado) | 0.1 % / 1 % |
| `placeholder_state_hits_pct` | Hits con placeholder | 0.5 % / 2 % |
| `rows`, `users`, `sessions`, `distinct_states` | Tamaño | info |
| `top5_states_hit_share_pct` | Concentración en las 5 páginas mayores | info |
| `peak_hour_of_day` | Hora pico (un pico de madrugada sugiere UTC) | info |
| `rows_kept_in_base_pct` | Filas con llaves válidas dentro de la ventana | info |
| `window_days`, `complete_weeks` | Días y semanas completas lunes–domingo | info |
| `missing_days` | Días sin datos | 1 / 3 |
| `anomalous_days` | Días inusuales | 3 / 10 |
| `avg_daily_sessions`, `daily_sessions_cv` | Promedio diario y variación | info |
| `states_appearing_late_or_ending_early` | Páginas que empiezan tarde o terminan antes | 1 / 3 |
| `unstable_states` | Páginas con huecos, volátiles o con salto de nivel | 1 / 4 |
| `max_weekly_<segmento>_share_swing_pts` | Mayor cambio semanal del mix de un segmento | info (hallazgo si > 10 pts) |
| `users_with_multiple_<segmento>_values_pct` | Usuarios vistos en más de un grupo | info |
| `users_observable_pct` | Usuarios cuya primera sesión es ≥ 30 días antes del fin | info |
| `nodes_kept_by_cap`, `other_label_hits_pct`, `sessions_touching_other_label_pct`, `steps_merged_by_cap_pct` | Efecto del tope de nodos | info |
| `navigation_drift_weeks` | Semanas con cambio de navegación | 1 / 3 |
| `median_weekly_flow_divergence` | Cambio semanal típico | info |
| Sesiones y usuarios (§3) | Mismas métricas de la sección siguiente | info |

Precisiones de implementación (JA-11):

- **Estado:** `fail` si `value ≥ fail_at`; `warn` si `value ≥ warn_at`; si no, `ok`. Un chequeo sin umbral o sin valor
  (`n/a`) es `info`.
- **Umbrales:** viven en un solo módulo, `ja.explore.thresholds`, y un test los compara con esta tabla. Porcentajes en
  puntos (0.1 = 0.1 %).
- **Columnas:** `journey_id` + las de arriba. `note` dice el conteo y su denominador, p. ej. `82 of 41323 rows read`.
- **Denominadores:**
  - **Fuente**, sobre todas las filas leídas (`run.json` → `source.rows_read`, duplicados incluidos): nulos de
    usuario, sesión, tiempo, segmentos y página; fechas ilegibles y futuras; duplicados; placeholders; espacios;
    mayúsculas; `dwell`. Los nulos de segmento cuentan por hit: un segmento que la fuente solo anota en algunos hits
    de la visita da un porcentaje alto aunque la sesión tenga valor.
  - **Integridad**, sobre todos los hits limpios (`events`, toda la historia): `event_id` en varias sesiones (filas
    más allá de la primera sesión), mismo nodo en el mismo segundo, sesiones con varios usuarios (sobre los
    `session_id` distintos) y sesiones de más de 24 h (sobre las visitas). Describen la fuente, no la ventana.
  - **Tamaño, tiempo y tope de nodos**, sobre la ventana (`eda_base`, `eda_daily`).
  - **Sesiones sin segmento** (`sessions_without_<segmento>_pct`, JA-16b, ADR 0001): sobre las sesiones del journey
    en la ventana (`eda_session_profile`); cuenta las que quedan `unknown`. Sección `quality`.
- **Mismo nodo en el mismo segundo:** se compara el nodo normalizado **antes del tope**. Dos páginas distintas que caen
  en `other_label` en el mismo segundo no son un tag disparado dos veces.
- **`states_with_case_variants`:** cantidad de páginas con más de una grafía. `note` lleva las filas con una grafía
  distinta de la canónica.
- **`rows_kept_in_base_pct`:** filas de `eda_base` sobre las filas leídas cuyo timestamp cae en la ventana.
- **`distinct_states` y `top5_states_hit_share_pct`:** sin `_MISSING`.
- **`peak_hour_of_day`:** desempate por la hora menor.
- **`avg_daily_sessions` y `daily_sessions_cv`:** sobre los días con datos; CV = desvío estándar muestral / media.
- **Efecto del tope:**
  - `nodes_kept_by_cap`: nodos con `kept` en `node_ranking`.
  - `steps_merged_by_cap_pct`: pasos que se fusionan porque dos páginas distintas seguidas caen en `other_label`, sobre
    los pasos que habría sin tope.
  - Sin tope, las cuatro filas valen `n/a`.

## 3. Sesiones y usuarios

| Métrica | Definición |
|---|---|
| `single_step_sessions_pct` | % de sesiones de un solo paso |
| `sessions_reaching_step_3_pct` | % de sesiones con ≥ 3 pasos |
| `median_hits_per_session`, media, p90 | Hits por sesión |
| `median_sessions_per_user`, media, p90 | Solo usuarios observables ≥ 30 días |
| `single_session_users_pct` | % de usuarios con una sola sesión |
| `session_goal_rate_pct` / `user_goal_rate_pct` | Journeys con meta. La de usuarios siempre es mayor (más visitas = más oportunidades) |
| `eda_session_profile.achieved_goal`, `attempted_goal` | Estado de la sesión: logró / empezó sin terminar / no logró |
| `hits_pre_funnel` | Hits antes del primer paso del embudo (quita los clics que agrega el formulario) |
| Chequeo de calidad | Hallazgo si más del 1 % de las sesiones que logran la meta no pasan por un nodo de intento |

Tablas de detalle: `eda_session_profile` (por sesión) y `eda_user_profile` (por usuario).

Precisiones de implementación (JA-12):

- **Universo:** las sesiones **del journey** que empiezan en la ventana (`sessions`, recortadas a `start_at`), no todo
  el tráfico de `eda_base`. Los hits por sesión son `n_hits`, desde el inicio.
- **`eda_session_profile`:**
  - Columnas: `journey_id, user_id, session_id, session_start, n_steps, n_hits, n_distinct_states, duration_secs,
    is_single_step, visit_type, entry_state, exit_state, achieved_goal, attempted_goal, goal_status, hits_pre_funnel`
    + una columna por segmento.
  - `goal_status` vale `achieved`, `attempted` o `not_achieved`.
  - Sin meta primaria `reaches_node` (engagement y educativo), las columnas de meta son nulas.
- **`hits_pre_funnel`:** hits antes del primer paso en un nodo del embudo de la meta primaria (`nodes`,
  `attempt_nodes`, `funnel_nodes` y las entradas de `funnels`). Si la sesión no llega al embudo, son todos sus hits.
- **`eda_user_profile`:** `journey_id, user_id, sessions, hits, first_seen, first_window_session, last_window_session,
  is_observable, sessions_with_goal, achieved_goal`.
  - `first_seen` es la primera visita del usuario en toda la historia (como `visit_type`).
  - Observable = `first_seen ≤ fin de datos − 30 días`.
- **Métricas en la data card** (todas `info`; secciones `sessions`, `users` y `goal`):
  - `median_/mean_/p90_hits_per_session` y `…_sessions_per_user`, con p90 por interpolación lineal; las de usuario,
    solo con observables.
  - `users_observable_pct`.
  - `goal_without_attempt_pct`: sesiones que logran la meta sin pasar por un `attempt_node`, sobre las que la logran.
    La oración del hallazgo (> 1 %) la escribe JA-15.
  - En journeys sin meta no hay filas `goal`.
- **"La de usuarios siempre es mayor" no es un teorema.** Lo que sí vale siempre es `user_goal_rate_pct` ≥ el promedio
  por usuario de su tasa de sesiones con meta. Hay igualdad con las dos tasas si cada usuario tiene una sola sesión.
  Contraejemplo de "siempre": A logra la meta en 3 de 3 sesiones y B en 0 de 1 → sesiones 75 %, usuarios 50 %. En los
  datos reales suele ser mayor (más visitas = más oportunidades).

## 4. Qué miran y quién visita

- **Participación en vistas de página** por nodo.
- **Concentración:** cuántas páginas cubren el 80 % de las sesiones.
- **Participación semanal de cada página** (`eda_state_weekly`: `week, state, sessions, week_sessions, share, complete_week`).
- **Mix de segmentos por semana.** Un salto brusco suele ser campaña o cambio de tracking, no de comportamiento.

Precisiones de implementación (JA-13):

- **`eda_state_weekly`:** `journey_id` + las columnas de arriba. Sobre `eda_base` (todo el tráfico), por semana del hit
  (lunes): `sessions` = visitas con algún hit en la página; `week_sessions` = visitas con algún hit esa semana;
  `share = sessions / week_sessions`. Sin `_MISSING`. `complete_week` = la semana lunes–domingo cae entera en la ventana.
- **Participación en vistas:** columna `overall_hit_share` de `eda_state_stability` (hits de la página / hits de la
  ventana), junto a `overall_session_share`.
- **Concentración:** `states_for_80pct_sessions` (`info`, sección `content`) = `ja.stats.paths_for_share(…, 0.8)` sobre
  las visitas por página. Cuenta pares visita × página: una visita que toca tres páginas suma en las tres.
- **Mix de segmentos** (sección `segments`): sobre las sesiones **del journey** de la ventana, con el valor de segmento
  de la sesión, por semana de `session_start`, solo semanas completas.
  - `max_weekly_<segmento>_share_swing_pts`: mayor |Δ| en puntos de la participación de un valor (nulo incluido) entre
    dos semanas completas seguidas. Nulo con menos de 2 semanas completas.
  - `users_with_multiple_<segmento>_values_pct`: usuarios con más de un valor no nulo en sus sesiones de la ventana.
  - `users_observable_pct` ya la escribe JA-12 (sección `users`).

## 5. Estabilidad de páginas (`eda_state_stability`)

Sobre semanas completas: `late_start` / `early_end` (aparece después de la primera semana / desaparece antes de la última),
`gaps` (semanas en cero entre su primera y última aparición), `volatile` (CV semanal > 0.40), `level_shift` (promedio de la
segunda mitad > 2× o < 0.5× la primera), `low_volume` (< 0.1 % de sesiones). Columnas: `state, overall_session_share,
first_seen, last_seen, complete_weeks_active, zero_weeks, weekly_cv, second_vs_first_half, flags`.

Precisiones de implementación (JA-13):

- **Columnas:** `journey_id, state, overall_session_share, overall_hit_share` + las de arriba. Una fila por página de
  `eda_base` (sin `_MISSING`). `flags` es texto separado por comas, en el orden de arriba (vacío si no hay).
- **Serie:** visitas por semana completa (`eda_state_weekly.sessions`, 0 en las semanas sin visitas).
  - `first_seen` / `last_seen`: lunes de la primera / última semana completa con visitas.
  - `weekly_cv`: desvío estándar muestral / media entre `first_seen` y `last_seen` (los huecos cuentan como 0); nulo
    con menos de 2 semanas.
  - `second_vs_first_half`: con un número impar de semanas, la del medio no cuenta; nulo si la primera mitad es 0.
  - `overall_session_share`: visitas de la ventana que tocan la página / visitas de la ventana.
- **Data card** (sección `stability`): `states_appearing_late_or_ending_early` cuenta `late_start` o `early_end`;
  `unstable_states` cuenta `gaps`, `volatile` o `level_shift`. **Ninguna cuenta las páginas `low_volume`**: con pocas
  visitas, huecos y volatilidad son ruido. `note` lista hasta 5 páginas.
- **Un link nuevo no es una página nueva:** el destino de un link que aparece una semana ya existía, así que no sale
  `late_start`; su volumen sube esa semana y puede salir `volatile` (p. ej. "Perfil" en `portada`). La deriva la mide §6.

## 6. Deriva de navegación (`eda_navigation_drift`)

Por semana, divergencia de Jensen-Shannon (base 2, 0–1) contra la ventana completa:

| Columna | Qué compara |
|---|---|
| `js_flow` | Distribución de "a dónde van" **desde cada página**, ponderada por volumen. Cambia con un link nuevo o rediseño, no con campañas |
| `js_joint` | Todas las transiciones juntas: también cambia con el mix de tráfico |
| `js_entry` | Dónde empiezan las sesiones |
| `js_flow_noise` | La divergencia que produciría solo el volumen de la semana (decidido: simulación multinomial con la distribución de la ventana, semilla fija, 50 réplicas, mediana) |
| `js_flow_excess`, `flow_z` | Exceso sobre el ruido y su z robusto |
| `is_drift_week` | `flow_z` > 3.5 |
| `top_drift_node` | Página cuyas salidas cambiaron más esa semana |

Precisiones de implementación (JA-14):

- **Columnas:** `journey_id, week, complete_week, transitions` + las de arriba. Una fila por semana (lunes) con datos en
  la ventana, también las parciales.
- **Transiciones:** pasos seguidos de una visita de `eda_base`, con los hits repetidos de la misma página colapsados y sin
  `_MISSING`, en la semana del hit de destino. **Entradas:** la primera página de cada visita, en la semana de su primer
  hit. La referencia es la ventana completa (incluye la semana que se mide). Se usan los nodos **con** tope, los mismos
  que ve el lector.
- **`js_flow`:** por origen, JS entre "a dónde van" esa semana y en la ventana; promedio ponderado por las transiciones de
  la semana desde cada origen.
- **`js_flow_noise`:** 50 réplicas; en cada una, por origen, `multinomial(transiciones de la semana, distribución de la
  ventana)`; mediana de los `js_flow` simulados. Un solo generador `rng_for(run.seed, "explore.drift")`, consumido en
  orden de semana y de origen.
- **`flow_z`:** `robust_z(js_flow_excess, mediana de js_flow_excess)` entre las semanas completas; nulo en las parciales,
  que nunca son de deriva.
- **`top_drift_node`:** el origen con mayor `peso × (JS − mediana de su JS simulado)`; desempate por nombre.
- **Redondeo:** las columnas float se guardan con 10 decimales. `log2` puede diferir en el último ulp entre plataformas,
  y sin redondear el golden de Windows no coincide con el de Linux (CI).
- **Data card** (sección `navigation`): `navigation_drift_weeks` (semanas completas con deriva; `note` las lista con su
  `top_drift_node`) y `median_weekly_flow_divergence` (mediana de `js_flow` en las semanas completas).
- **Límite conocido:** un link nuevo hacia una página que el tope agrupa en `other_label` no se distingue si el origen ya
  enlazaba a `other_label` (le pasa a `articulos`, ver 08 §2.1). Medirlo sobre los nodos antes del tope se probó y da
  falsos positivos: los destinos poco frecuentes hacen ruidosa la JS.

## 7. Hallazgos y resumen

- `eda_findings`: una oración generada por reglas a partir de los números. Columnas: `finding_id, category, type (context |
  data_issue | insight | caveat), severity (critical | attention | info), headline, metric, value, section`.
- `eda_summary`: `facts_json` (diccionario con journey, config, volumen, calidad, cobertura, nodos, segmentos, sesiones, usuarios y
  meta), `brief_markdown` (los hallazgos en orden de lectura) y `n_findings`.
- El brief es apto para que un agente redacte un documento: **solo puede usar los números de `facts_json` y de los hallazgos**,
  mantiene los caveats y separa problemas de datos de comportamiento.

Precisiones de implementación (JA-15):

- **Columnas:** `journey_id` + las de arriba en las dos tablas. `eda_summary` tiene una fila. Textos en inglés (D5).
- **Reglas** (`ja.explore.findings`; una función por regla). La severidad sale del estado del chequeo en la card:
  `fail` → `critical`, `warn` → `attention`, el resto → `info`.

  | `finding_id` | Tipo | Dispara si |
  |---|---|---|
  | `context.window` | context | siempre (días, sesiones y usuarios de la ventana) |
  | `quality.<check>` | data_issue | un chequeo de las secciones `source` o `quality` está en `warn` o `fail` |
  | `volume.missing_days` | data_issue | hay días faltantes (lista las fechas) |
  | `volume.anomalous_days` | insight | hay días inusuales (fecha y el z de mayor valor absoluto entre sesiones y hits) |
  | `navigation.drift.<semana>` | insight | una semana completa con deriva (con `top_drift_node` y `flow_z`) |
  | `segments.max_weekly_<seg>_share_swing_pts` | caveat (`attention`) | el salto semanal del mix es > 10 pts |
  | `stability.unstable_states`, `stability.states_appearing_late_or_ending_early` | caveat | el conteo es > 0 |
  | `goal.goal_without_attempt_pct` | data_issue (`attention`) | > 1 % |
  | `users.users_observable_pct` | caveat (`info`) | < 100 % |

- **Orden de lectura:** severidad (`critical`, `attention`, `info`) → `category` → `finding_id`.
- **`facts_json`** (JSON con llaves ordenadas): `journey`, `config`, `volume`, `quality`, `coverage`, `nodes`,
  `segments`, `sessions`, `users`, `goal` (nulo sin meta) y `navigation`.
  - Cada sección trae los valores de la card de su sección.
  - `quality` trae además, por chequeo, `unit`, `status`, `warn_at` y `fail_at`.
  - `volume` agrega `missing_dates` y `anomalous_dates`; `nodes`, las listas de páginas de estabilidad; `navigation`,
    `drift_weeks`; `users`, `observable_days`.
  - Un z infinito (MAD = 0) queda nulo y el texto dice `n/a`.
- **`brief_markdown`:** título, la línea "Descriptive only" y los hallazgos agrupados por tipo (Context, Data issues,
  Caveats, Behavior), en orden de lectura dentro de cada grupo. Los números de los textos usan un solo formato (entero, o
  hasta 2 decimales). Un test exige que cada número del brief esté en `facts_json` o en `eda_findings.value`, y que
  ningún texto use lenguaje causal.
