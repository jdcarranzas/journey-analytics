# 05 · Paths: ¿qué rutas y qué páginas van de la mano con el éxito?

Cada análisis se repite **por meta** (la primaria y cada meta `return`) y por grupo de segmento.

## 1. Rutas

- **Ruta** = el camino de la sesión con los nodos agrupados por `path_grouping.map` (solo aquí; el resto del motor usa los nodos
  originales), colapsando las repeticiones seguidas que generen la agrupación o la exclusión de pasos, y cortado a `max_steps` pasos. Si era más largo, la
  clave termina en "…" y `route_steps` = `max_steps + 1`.
- **Journeys con meta:** la ruta es la **parte de descubrimiento**: se corta justo antes de la meta y excluye `key_exclude`
  (pasos del embudo, intento, terminales, Exit). Responde "de quienes descubrieron por aquí, ¿cuántos llegaron?". Sin esto el
  ranking es circular: toda ruta que no convierte termina donde la persona se fue. En una meta `return` la ruta es la sesión completa.
- **Grupos de una meta:** `ALL`, los segmentos de la config, `visit_type` y los `extra_segments` de esa meta, sobre las sesiones
  que cuentan para ella (en `return`, sin las censuradas). En `segment_coverage`, `analysis` = `<tabla>/<meta>`.
- Las sesiones sin ningún paso de descubrimiento (entraron directo al proceso) van a la clave
  **"(funnel only — no discovery)"**: se reportan aparte y **no** entran al ranking ni a la tasa base.

### 1.1 `path_summary` (ruta × meta × grupo)

| Columna | Definición |
|---|---|
| `path_key`, `route_steps` | Ruta y número de pasos |
| `sessions`, `users`, `goal_sessions`, `goal_rate` | Volumen y tasa de la meta |
| `ci_low`, `ci_high` | Wilson 95 % con sesiones como base |
| `ci_low_users`, `ci_high_users` | Wilson con usuarios como base (usuarios que lograron / usuarios de la ruta) |
| `base_rate` | Tasa de todas las sesiones (sin "funnel only") |
| `base_rate_same_length` | Tasa de las rutas con el mismo `route_steps` |
| `efficiency_tier` | `better` (todo el IC sobre `base_rate`) · `similar` · `worse` (todo el IC debajo) |
| `eligible` | `sessions ≥ min_sessions` **y** `users ≥ min_users` |
| `efficiency_rank` | Solo elegibles, ordenados por `ci_low` desc (desempate: `sessions` desc, `path_key`). Una ruta chica con suerte no le gana a una grande y sólida |
| `volume_rank` | Por `sessions` desc (desempate `path_key`) |
| `avg_steps`, `avg_revisits`, `avg_pingpong`, `pct_with_loop` | Comportamiento en la ruta: solo los pasos que la forman, con los nodos originales y sin el corte de `max_steps` |
| `loops_per_session` | Promedio de (revisitas + ping-pong) por sesión |
| `friction` | Low / Medium / High por **terciles** (rango más cercano) de `loops_per_session` entre rutas elegibles; nula con menos de 3 elegibles o si `loops_per_session` no varía entre ellas (p. ej. todas en 0) |
| `low_confidence` | No elegible |

Para metas `return`, las sesiones censuradas no cuentan.

KPI de lectura: "X de las 5 rutas más transitadas rinden peor que el promedio".

### 1.2 Diversidad (`path_entropy`)

Por meta y grupo, y para `group` ∈ {all, achieved, not_achieved}: `sessions, distinct_paths, entropy_bits, normalized_entropy
(entropía / log2(distinct_paths)), paths_for_80pct`. "(funnel only — no discovery)" no cuenta: no es una ruta.

## 2. Crédito: ¿qué páginas ayudan a llegar a la meta?

Sobre la cadena de Markov de primer orden ([04 §7](04-friction.md#7-cadena-de-markov-absorbente)), por meta.

- **Removal effect** de la página X = 1 − p'(meta | Start) / p(meta | Start), donde p' se calcula quitando X: las transiciones
  que iban a X se redirigen a `Exit site`.
- `removal_share` = removal effect / Σ removal effects.
- **Removal effect por alcance** (`removal_effect_per_reach`) = removal effect / `session_reach` de la página (sesiones
  del grupo que la visitan / sesiones del grupo). El removal effect mide cuánto se pierde en total y crece con el tráfico;
  éste mide cuánto ayuda a quien pasa. Los reportes muestran los dos.
- **Cadena de una meta `return`:** la sesión completa, sin corte en los terminales y sin las sesiones censuradas; el
  último paso va a un absorbente `Returned` si la sesión volvió y a `Exit site` si no. Se valida igual que la de la
  primaria: p(`Returned` | Start) y los pasos desde Start deben dar lo observado.
- **Crédito de contenido** (`content_share`): el mismo reparto renormalizado **solo entre páginas de contenido**: se excluyen
  pasos estructurales, nodos de inicio, terminales, las cubetas `nodes.other_label` y `_MISSING` (no son páginas que alguien
  pueda mejorar) y páginas con < `min_page_sessions`. El muro y el paso 1 del formulario tienen
  removal effect alto por ser obligatorios, no por aportar valor.
- **Reglas simples** para comparar: `first_touch`, `last_touch`, `linear` (+ versiones `_content`). Si coinciden con el removal
  effect, la señal es más robusta. "Solo la última página" (`last_touch_content`) vs el crédito muestra qué páginas hacen su
  trabajo antes en la visita. Se calculan sobre las sesiones cuyo primer absorbente es la meta, con sus páginas antes de
  ella (en `return`, la sesión completa); una sesión que llega a la meta sin pasar por ninguna página no cuenta. `linear`
  reparte 1 entre las páginas **distintas** de la sesión; las `_content` aplican la misma regla mirando solo las páginas de
  contenido. Cada regla suma 1 por meta y grupo, o es nula si nadie llega.
- **Intervalos** (`re_low`, `re_high`) por **bootstrap de usuario** (N06): `bootstrap_reps` réplicas; cada una sortea con
  reposición tantos usuarios como tiene el grupo y pesa cada transición por las veces que salió su usuario, así que todas
  las sesiones de una persona viajan juntas. El intervalo son los percentiles 2.5 y 97.5. Azar de
  `rng_for(seed, "paths.bootstrap/<meta>/<segmento>=<valor>")`. Solo en grupos con ≥ `min_bootstrap_sessions`; en los
  demás quedan nulos y `segment_coverage` registra `attribution_bootstrap/<meta>` (y `page_value_bootstrap`) como
  `skipped`, también para `ALL` si no llega.
- Si p(meta | Start) = 0 en un grupo, sus efectos son 0 y los shares quedan nulos (no NaN silencioso).

Tabla `attribution` (página × meta × grupo, solo las páginas de la cadena): `sessions_with_state, is_content,
p_goal_from_start, removal_effect, re_low, re_high, removal_share, content_share, removal_effect_per_reach, first_touch,
last_touch, linear, first_touch_content, last_touch_content, linear_content`. `sessions_with_state` = sesiones del grupo que
visitan la página, como `step_metrics.sessions`.

## 3. Valor de navegación (todos los journeys, `page_value`)

Lo mismo que el removal effect pero sobre los **pasos esperados por sesión**: cuántos pasos se perderían si la página
desapareciera (quien iba a ella se va). `depth_loss_steps`, `depth_loss_share` con intervalo bootstrap de usuario (`dl_low`, `dl_high`, como en §2),
`value_share` entre páginas de contenido, como en §2 (nulo en las demás), `expected_steps_from_start`. Chequeo: pasos esperados desde Start =
promedio observado (1e-9); si no, la corrida falla, como en Friction. Es la cadena de Friction (04 §7), por grupo y sin meta en la
clave: una fila por página × grupo. Quitar una página manda a `Exit site` a quien iba a ella: se pierde la probabilidad de
pasar por ella por los pasos esperados desde ella.

## 4. Retornos

| Métrica | Definición |
|---|---|
| `returned_<N>d` | Ver [01 §5.4](01-datos-entrada.md#54-retorno-returned_nd). "Volver" = volver **a los datos de este journey** |
| Retorno dirigido | `returned__<meta>` |
| Tasa de retorno | % de sesiones seguidas de retorno, sin censuradas |
| Nuevos vs recurrentes | Tasa por `visit_type` |
| Segundo resultado | En journeys con meta: retorno por tipo de visita y según si se logró la meta (`achieved_primary_goal` como segmento extra), y las páginas con más crédito para volver |
