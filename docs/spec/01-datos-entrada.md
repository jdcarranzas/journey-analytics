# 01 · Datos de entrada y Builder

El Builder convierte hits en tres tablas base: `events` (hit a hit), `runs` (pasos) y `sessions` (una fila por sesión). Todo lo
demás se calcula a partir de ellas.

## 1. Contrato de entrada (hit-level)

La fuente es una tabla (parquet o CSV) con una fila por hit. Los nombres de columna reales se mapean en `columns` de la config.

| Rol (`columns.<rol>`) | Obligatorio | Tipo | Notas |
|---|---|---|---|
| `user` | sí | str | Identificador del visitante |
| `session` | sí | str | Identificador de la visita. **Una sesión se identifica por (`user`, `session`)**, nunca por `session` solo |
| `timestamp` | sí | str o datetime | Se parsea; los no parseables se cuentan en Explore y se descartan |
| `node` | sí | str | Nombre de la página o categoría |
| `event_id` | sí | str | Identificador del hit. **Solo desempata**, no ordena (puede no ser consecutivo) |
| `order_tiebreak` | no | int | Contador de página dentro de la visita; desempata hits del mismo segundo antes que `event_id` |
| `dwell` | no | num | Tiempo en página reportado por la fuente; solo respaldo |
| `visit_num` | no | int | Contador de visitas de la fuente; solo para un chequeo de calidad, no se usa para `visit_type` |

Segmentos (`segments.<nombre>`): columnas adicionales de la fuente, p. ej. `channel` y `device`.

## 2. Normalización de nodos

1. `trim` de espacios. Si `nodes.case_insensitive` es `true`, se unifican variantes de mayúsculas tomando la variante más
   frecuente como nombre canónico (desempate alfabético).
2. Nulos, vacíos y valores de `nodes.unclassified_values` (p. ej. "Not Available", "(not set)") se convierten en `_MISSING`.
   Se conservan (son parte de la visita) pero **nunca se nombran como hallazgo**.
3. `nodes.map` opcional: renombra o agrupa nodos crudos antes de todo lo demás. El valor crudo queda en `state_raw`.
4. **Tope de nodos** (`nodes.top_n_by_users`): solo los N nodos con más usuarios distintos conservan su nombre; el resto pasa a
   `nodes.other_label` (p. ej. "Other (outside top 30)"). Los nodos declarados en la config (metas, embudos, terminales,
   `start_at`, framework) **siempre** se conservan. Tabla `node_ranking`: `node, users, rank, kept, reason`. Desempate del
   ranking por nombre.

## 3. `events` (un hit por fila)

- **Orden dentro de la sesión:** `timestamp`, luego `order_tiebreak` (si existe), luego `event_id`. Partición por
  (`user_id`, `session_id`).
- Columnas: `hit_id, state_raw, state, ts, dwell_reported, visit_num, order_tiebreak, hit_idx, prev_state, next_state,
  secs_to_next, is_entry, same_ts_as_prev` + una columna por segmento.
- **Tiempo en página (`secs_to_next`)** = segundos hasta el siguiente hit de la sesión. El `dwell` reportado se usa solo si no hay
  hit siguiente. La última página de la sesión normalmente queda sin tiempo.
- Duplicados exactos se eliminan (y se cuentan en Explore). "Exacto" = idéntico en **todas** las columnas de la fuente; se
  conserva la primera aparición.
- Si dos hits empatan en timestamp, `order_tiebreak` y `event_id`, el último desempate es el orden de la fila en la fuente
  (llave única; el orden queda determinista).
- El `dwell` reportado solo se usa como respaldo si es ≥ 0 (los negativos se cuentan en Explore, no se usan).

## 4. `runs` (pasos)

Un paso = una racha de hits consecutivos en el mismo nodo.

| Columna | Definición |
|---|---|
| `run_idx` | Posición del paso en la sesión (1, 2, …) |
| `state` | Nodo del paso |
| `run_start_ts` | Timestamp del primer hit de la racha |
| `hits_in_run` | Hits colapsados en el paso |
| `dwell_run` | Suma de `secs_to_next` de la racha |
| `is_exit_run` | Es el último paso de la sesión |
| `prev_run_state` | Nodo del paso anterior (`Start` para el primero) |
| `is_revisit` | El nodo ya apareció antes en la sesión |
| `is_pingpong` | Patrón A → B → A: el paso actual es igual al de dos pasos atrás |

## 5. `sessions` (una fila por sesión)

### 5.1 Inicio de la sesión (`sessions.start_at`)

Opcional. Si la config declara nodos de inicio, la sesión **empieza en la primera visita a uno de esos nodos** (p. ej. "qué hace
la gente después de llegar a la portada"). Lo anterior no se analiza; se guarda solo el nodo inmediatamente anterior en
`pre_start_node` y la cantidad en `steps_before_start`. Las sesiones que nunca tocan un nodo de inicio quedan fuera del journey.
El retorno y el tipo de visita siguen usando la visita completa.

### 5.2 Columnas

`n_steps, n_distinct_states, n_revisits, n_pingpong, n_hits, total_dwell_secs, session_start, session_end, duration_secs,
is_single_step, path (lista), path_str ("A › B › C"), entry_state, exit_state, session_rank, visit_type,
days_since_prev_session, next_session_start, days_to_next_session, returned_<N>d, returned__<meta>, outcome__<meta>,
outcome__<meta>__step, achieved_primary_goal, start_step, pre_start_node, steps_before_start` + flags de nodo
(`sessions.node_flags`) + una columna por segmento.

### 5.3 Tipo de visita (`visit_type`)

Calculado por el motor a partir de toda la historia del usuario (no del contador de la fuente):

- **new:** primera sesión del usuario en los datos;
- **returning:** cualquier sesión posterior;
- **unknown:** primera sesión dentro de los primeros 30 días de datos (la persona pudo visitar antes de que empiecen los datos).

### 5.4 Retorno (`returned_<N>d`)

`1` si la siguiente sesión del mismo usuario empieza dentro de N días desde el **fin** de esta sesión; `0` si no.
**Censura:** si entre el fin de la sesión y el fin de los datos hay menos de N días, el valor es nulo y la sesión no cuenta en las
tasas de retorno. N por defecto: 7, 14 y 30.

**Retorno dirigido** (meta `return` con `to` y/o `via`): la siguiente sesión dentro de N días vuelve **a** ciertos nodos y/o
**a través de** cierto valor de un segmento (p. ej. canal orgánico). Columna `returned__<meta>`.

### 5.5 Metas `reaches_node`

- `outcome__<meta>` = 1 si la sesión toca alguno de `nodes`; `outcome__<meta>__step` = paso donde llega por primera vez.
- `achieved_primary_goal` = `outcome__<meta primaria>`.
- `attempted` = toca un `attempt_node` sin llegar a la meta.

### 5.6 Segmentos

- El valor de la sesión es el **primer valor no nulo en orden de hits**; si no hay, `unknown`.
- Solo los `segments_max_values` (6) valores más frecuentes conservan su nombre; el resto es `Other`.
- `visit_type` se agrega como segmento a todos los journeys.
- Todo resultado agregado se calcula para `ALL` y para cada valor de cada segmento.
- Los análisis pesados (Markov, red, bootstrap) se omiten en grupos chicos (ver umbrales en [02-configuracion.md](02-configuracion.md));
  la tabla `segment_coverage` lista qué se incluyó y qué se omitió, con el motivo.

### 5.7 Precisiones de implementación

- `n_steps`, `path`, métricas de pasos, metas y flags usan los pasos **desde el inicio** (`start_at`); `session_start`,
  `session_end`, `duration_secs`, `session_rank`, retornos y `visit_type` usan la **visita completa**.
- `runs` también se recorta al inicio (`run_idx` vuelve a empezar en 1 y el primer `prev_run_state` es `Start`); `events`
  guarda todos los hits de la visita.
- `dwell_run` / `total_dwell_secs` quedan nulos si ningún hit del paso / de la sesión tiene tiempo.
- `visit_type = unknown`: primera sesión del usuario que empieza antes de `inicio de datos + 30 días`.
- `returned_<N>d`: la siguiente sesión empieza a ≤ N días del fin de ésta (incluido). Censurada si
  `fin de datos − fin de la sesión < N días`.
- `returned__<meta>` existe para **toda** meta `return` (sin `to`/`via` = retorno a `days` días). Con `to`/`via`, la
  condición se evalúa sobre la **siguiente** sesión del usuario.
- `attempted__<meta>` por cada meta `reaches_node`; `attempted` es el de la meta primaria (nulo si no hay).
- Segmentos: el top de `max_values` se cuenta sobre las sesiones del journey (desempate alfabético); `unknown` no compite
  por el top.

## 6. Ventana de análisis y muestreo

- El Builder **siempre** procesa toda la historia (la necesitan `visit_type` y los retornos).
- Explore, Friction y Paths usan solo las sesiones que **empiezan** dentro de la ventana: los últimos `analysis.window_days` días
  contados desde el último día con datos. Sin `window_days` = historia completa.
- `run.sample_pct`: corre sobre un porcentaje fijo de **usuarios** (hash determinista del id). Una corrida muestreada nunca
  escribe historial.
- **Filas que salen de la base** (se cuentan para Explore): usuario o sesión nulos o vacíos, timestamp nulo o ilegible,
  timestamp posterior a `run.now` (cuando está definido; una fecha sola = hasta el final de ese día) y fuera de
  `source.date_start`/`date_end`.

## 7. Chequeos internos del Builder (fallan la corrida si no se cumplen)

1. Ningún hit duplicado después de deduplicar.
2. `sum(hits_in_run)` por sesión = hits de la sesión.
3. `n_steps` = filas de `runs` por sesión.
4. Cada sesión aparece una sola vez en `sessions`.
5. `visit_type` es `new` exactamente una vez por usuario (salvo `unknown`).
6. Retornos: nulo si y solo si la sesión está censurada.
