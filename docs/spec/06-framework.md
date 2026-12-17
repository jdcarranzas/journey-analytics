# 06 · Marco de etapas (journeys educativos)

Para contenido estructurado donde el objetivo no es una transacción sino ayudar a la gente a pasar de la incertidumbre a una
decisión informada. Es un journey de engagement con este bloque encima. Todo es configurable: el motor no conoce ningún tema.

## 1. Config

```json
"framework": {
  "stages": { "Entender": ["Serie: Fundamentos"], "Aprender": ["Serie: Opciones"], "Evaluar": ["Serie: Comparar"],
              "Decidir": ["Serie: Siguientes pasos"] },
  "lateral": { "Ya soy usuario": ["Serie: Uso diario"], "Noticias": ["Serie: Noticias"] },
  "states": { "Comprensión": ["Entender", "Aprender"], "Confianza": ["Evaluar", "Decidir"] },
  "start_state": "Incertidumbre",
  "next_action_state": "Acción siguiente",
  "next_action_nodes": ["Asesoría"],
  "assistant_nodes": ["Asistente"],
  "min_read_secs": 30,
  "explore_min_pages": 2,
  "friction_min_backtracks": 2,
  "quick_answer": true
}
```

`stages` es una escalera **ordenada** (el orden del JSON es el orden de la escalera).

## 2. Conceptos

| Concepto | Definición |
|---|---|
| Etapa | Un peldaño de la escalera; cada nodo del marco pertenece a una |
| Grupo lateral | Contenido del tema que no es peldaño: cuenta como lectura, no como progreso |
| Lectura significativa | Una página del marco con tiempo ≥ `min_read_secs` |
| Acción siguiente | Visitar un `next_action_node`, en cualquier momento de la visita |
| Grupo / etapa de entrada | Grupo de la primera página del marco / etapa de la primera página de la escalera |
| Etapa máxima | La etapa más alta alcanzada con lectura significativa |
| Avance de etapas (`stage_gain`) | Etapa máxima − etapa de entrada |
| Retrocesos (`stage_moves_back`) | Veces que la visita pasa a una etapa anterior |
| Estado del consumidor | El estado más lejano: `start_state` si no hubo lectura significativa; el de `states` que contiene la etapa máxima leída; `next_action_state` si llegó a la acción siguiente |
| Modo de asistencia | `content` (solo contenido) · `assistant` (solo nodos de asistente) · `hybrid` · `none` |

### 2.1 Precisiones (D3 de la tanda 07)

- **Página del marco:** un nodo de `stages` (la escalera) o de `lateral`. La acción siguiente y el asistente no son
  páginas del marco, pero una visita que toca cualquier nodo del marco (`all_nodes`) está **en el marco**. Las visitas que
  no tocan ninguno quedan con todas las columnas del marco nulas.
- **Lectura significativa:** se mide sobre los pasos (`runs`): `dwell_run` ≥ `min_read_secs`. `dwell_run` ya usa el
  `dwell` reportado como respaldo en el último hit (D04); un paso sin tiempo no es lectura.
- **Entrada por lateral:** `entry_group` = ese grupo lateral y `entry_stage` = la primera etapa de la escalera que la
  visita toca después (nula si ninguna).
- **`stage_gain`:** nulo si falta `entry_stage` o `max_stage`. Puede ser negativo (entra en una etapa alta sin leerla y
  lee una más baja).
- **`stage_moves_back`:** sobre la secuencia de pasos de la escalera (sin laterales ni las demás páginas), las veces que
  la etapa baja.
- **`read_pages`:** páginas del marco distintas con lectura.
- **`consumer_state`:** si una etapa está en más de un estado, cuenta el primero en el orden de la config; una etapa que
  no está en ningún estado da `start_state`.
- **`assist_mode`:** `content` = lectura sin asistente; `assistant` = asistente sin lectura; `hybrid` = los dos;
  `none` = ni lectura ni asistente.
- **Tipos:** `reached_next_action` es 0/1 (`Int8`), como las demás metas; `next_action_step` es el `run_idx` de la
  primera visita a la acción siguiente.

## 3. Tipo de journey de la sesión (`journey_type`)

Se evalúa en este orden; gana la primera regla que se cumple:

| Tipo | Regla |
|---|---|
| High-value | Llega a la acción siguiente |
| Friction | ≥ `friction_min_backtracks` idas y vueltas sin avanzar a una etapa posterior |
| Unresolved | Sin lectura significativa |
| Exploratory | Avanza a una etapa posterior o lee ≥ `explore_min_pages` páginas del marco |
| Quick answer | Lee una página y nada más (si `quick_answer` es true) |

Precisiones (D4 de la tanda 07):

- **Friction:** `stage_moves_back` ≥ `friction_min_backtracks` y `stage_gain` ≤ 0 (un `stage_gain` nulo cuenta como 0).
- **Unresolved:** `read_pages` = 0.
- **Exploratory:** `stage_gain` > 0 o `read_pages` ≥ `explore_min_pages`.
- **Quick answer:** `read_pages` = 1, si no fue Exploratory.
- **Toda visita del marco tiene exactamente un tipo:** la que no cumple ninguna regla queda `Unresolved`; es el caso de
  una sola lectura con `quick_answer = false`, o de dos lecturas sin avanzar con `explore_min_pages` = 3.
- **Visitas fuera del marco:** `journey_type` nulo.

## 4. Salidas

Columnas en `sessions`: `entry_group, entry_stage, max_stage, stage_gain, stage_moves_back, read_pages, reached_next_action,
next_action_step, consumer_state, journey_type, assist_mode`.

Vistas:

- Sesiones en el marco y su % del total.
- Distribución de `journey_type` y de `consumer_state`.
- % que llega a la acción siguiente según la etapa de entrada.
- **¿Llegan más lejos cuando vuelven?** Usuarios con más de una visita que no llegaron a la acción en la primera: % cuyas visitas
  posteriores alcanzan un estado más lejano.
- Por modo de asistencia: % de sesiones, % que llega a la acción siguiente, % que vuelve.

## 5. Cuidados de lectura

- Una visita corta o salir del sitio no es necesariamente malo: quien ya conoce el tema puede resolver en una página, y salir a un
  recurso oficial puede ser un éxito.
- Una visita que empieza directo en la acción siguiente cuenta como llegada (el reporte lo aclara).

## 6. Vista combinada (fase posterior)

Dos journeys del mismo tema (p. ej. "el tema como una sección del sitio" y "dentro del tema") se muestran lado a lado con sus
etiquetas. Sus números no tienen por qué coincidir: cuentan cosas distintas. Requiere `output.report_parts`.
