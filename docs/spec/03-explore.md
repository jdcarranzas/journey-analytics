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
| `null_<segmento>_pct`, `null_or_blank_state_pct` | % sin segmento o sin nombre de página | 1 % / 5 % |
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

## 4. Qué miran y quién visita

- **Participación en vistas de página** por nodo.
- **Concentración:** cuántas páginas cubren el 80 % de las sesiones.
- **Participación semanal de cada página** (`eda_state_weekly`: `week, state, sessions, week_sessions, share, complete_week`).
- **Mix de segmentos por semana.** Un salto brusco suele ser campaña o cambio de tracking, no de comportamiento.

## 5. Estabilidad de páginas (`eda_state_stability`)

Sobre semanas completas: `late_start` / `early_end` (aparece después de la primera semana / desaparece antes de la última),
`gaps` (semanas en cero entre su primera y última aparición), `volatile` (CV semanal > 0.40), `level_shift` (promedio de la
segunda mitad > 2× o < 0.5× la primera), `low_volume` (< 0.1 % de sesiones). Columnas: `state, overall_session_share,
first_seen, last_seen, complete_weeks_active, zero_weeks, weekly_cv, second_vs_first_half, flags`.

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

## 7. Hallazgos y resumen

- `eda_findings`: una oración generada por reglas a partir de los números. Columnas: `finding_id, category, type (context |
  data_issue | insight | caveat), severity (critical | attention | info), headline, metric, value, section`.
- `eda_summary`: `facts_json` (diccionario con journey, config, volumen, calidad, cobertura, nodos, segmentos, sesiones, usuarios y
  meta), `brief_markdown` (los hallazgos en orden de lectura) y `n_findings`.
- El brief es apto para que un agente redacte un documento: **solo puede usar los números de `facts_json` y de los hallazgos**,
  mantiene los caveats y separa problemas de datos de comportamiento.
