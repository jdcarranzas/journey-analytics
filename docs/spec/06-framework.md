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

## 3. Tipo de journey de la sesión (`journey_type`)

Se evalúa en este orden; gana la primera regla que se cumple:

| Tipo | Regla |
|---|---|
| High-value | Llega a la acción siguiente |
| Friction | ≥ `friction_min_backtracks` idas y vueltas sin avanzar a una etapa posterior |
| Unresolved | Sin lectura significativa |
| Exploratory | Avanza a una etapa posterior o lee ≥ `explore_min_pages` páginas del marco |
| Quick answer | Lee una página y nada más (si `quick_answer` es true) |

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
