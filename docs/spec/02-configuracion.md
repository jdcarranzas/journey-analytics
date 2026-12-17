# 02 · Configuración por journey

Un journey = un archivo `configs/<journey_id>.json`. La config se valida al cargar (modelo tipado, p. ej. pydantic) y produce
**campos derivados** que el resto del motor usa. Un error de config falla rápido con un mensaje que dice qué campo y por qué.

## 1. Ejemplo (journey sintético con meta)

```json
{
  "journey_id": "eventos",
  "description": "Journey sintético con meta: descubrir eventos y registrarse",
  "source": { "path": "data/synthetic/eventos.parquet", "date_start": null, "date_end": null },
  "columns": {
    "user": "visitor_id", "session": "visit_id", "timestamp": "ts", "node": "page_group",
    "event_id": "hit_id", "order_tiebreak": "page_counter", "dwell": "seconds_on_page", "visit_num": "visit_number"
  },
  "segments": { "channel": "channel", "device": "device_type" },
  "nodes": { "top_n_by_users": null, "case_insensitive": true, "unclassified_values": ["Not Available", "(not set)"] },
  "goals": [
    { "name": "registration", "label": "Registration", "type": "reaches_node", "primary": true,
      "nodes": ["Confirmación"], "attempt_nodes": ["Formulario paso 1"], "funnel_nodes": ["Muro de login"] },
    { "name": "return_30d", "label": "Comes back within 30 days", "type": "return", "days": 30 }
  ],
  "funnels": [
    { "name": "registro", "entry": "Formulario paso 1", "complete": "Confirmación", "interrupt": "Muro de login" }
  ],
  "other_terminals": { "Left for another section": ["Portada general", "Cuenta"] },
  "path_grouping": { "map": { "Tema: Salud": "Página de tema", "Tema: Dinero": "Página de tema" }, "max_steps": 6 },
  "analysis": { "window_days": 90 },
  "run": { "sample_pct": null, "seed": 20261210 },
  "output": { "persist": "core", "history": true, "dir": "out" }
}
```

## 2. Bloques y campos

| Bloque | Campo | Default | Significado |
|---|---|---|---|
| raíz | `journey_id` | — | `[a-z0-9_]+`; prefijo de tablas y reportes |
| | `description`, `owner` | null | Texto libre |
| `source` | `path` | — | Archivo de hits (parquet/CSV) |
| | `date_start`, `date_end` | null | Recorte de la fuente (incluyente) |
| `columns` | ver [01](01-datos-entrada.md#1-contrato-de-entrada-hit-level) | — | Mapeo de roles a columnas |
| `segments` | `<nombre>: <columna>` | {} | Segmentos de la fuente |
| | `max_values` | 6 | Valores con nombre propio; el resto `Other` |
| `nodes` | `top_n_by_users` | null | Tope de nodos con nombre |
| | `other_label` | "Other (outside top N)" | Etiqueta del resto |
| | `case_insensitive` | false | Unificar variantes de mayúsculas |
| | `unclassified_values` | [] | Placeholders → `_MISSING` |
| | `map` | {} | Renombrar/agrupar nodos crudos |
| `goals[]` | `name`, `label` | — | Nombre técnico y etiqueta legible |
| | `type` | — | `reaches_node` o `return` |
| | `primary` | false | Solo una meta `reaches_node` puede ser primaria |
| | `nodes`, `attempt_nodes`, `funnel_nodes` | [] | Solo `reaches_node` |
| | `days` | 30 | Solo `return` |
| | `to`, `via` | null | Solo `return`: retorno dirigido a nodos / por un valor de segmento (`{"segment": "channel", "value": "Organic"}`) |
| | `extra_segments` | [] | Segmentos adicionales solo para esta meta (`achieved_primary_goal`, `attempted`, un flag de nodo u otro segmento declarado; otro nombre es error) |
| `funnels[]` | `name`, `entry`, `complete`, `interrupt` | — | `interrupt` opcional |
| `other_terminals` | `<etiqueta>: [nodos]` | {} | Terminales distintos de la meta y de Exit site |
| `sessions` | `start_at` | [] | Nodos de inicio ([01 §5.1](01-datos-entrada.md#51-inicio-de-la-sesión-sessionsstart_at)) |
| | `node_flags` | {} | `<flag>: [nodos]` → columna 0/1 en `sessions` |
| `path_grouping` | `map` | {} | Agrupación de nodos **solo** para rutas |
| | `unmapped_label` | null | null = el nodo conserva su nombre |
| | `max_steps` | 6 | Largo máximo de la ruta (más largo → termina en "…") |
| `thresholds` | `min_sessions` / `min_users` | 200 / 100 | Elegibilidad de rutas |
| | `min_page_sessions` | 50 | Mínimo por página y por grupo de comparación |
| | `min_edge_transitions` | 30 | Aristas más chicas no se dibujan en red/Sankey |
| | `min_path_visits` | 30 | Backoff del Markov con memoria |
| | `min_segment_sessions` | 1000 | Grupos más chicos no corren análisis pesados |
| | `min_bootstrap_sessions` | 5000 | Bootstrap solo en grupos de este tamaño o más |
| | `bootstrap_reps` | 200 | Réplicas de bootstrap |
| | `link_min_lift` | 2.0 | `link_gaps`: lift mínimo de "posible enlace faltante" |
| | `link_missing_max_share` | 0.10 | `link_gaps`: "posible enlace faltante" si `direct_share` es menor que esto |
| | `link_linked_min_share` | 0.30 | `link_gaps`: "enlazadas" si `direct_share` es al menos esto |
| `engagement` | `max_position` | 10 | Último paso comparado en el índice de engagement |
| | `min_position_visits` | 30 | Mínimo de visitas por (página, paso) |
| | `include_start_nodes` | false | Incluir nodos de inicio en el índice |
| `analysis` | `window_days` | null | Ventana; null = historia completa |
| `run` | `sample_pct` | null | Muestreo por usuario |
| | `seed` | fijo | Semilla global; cada análisis deriva la suya de ésta + su nombre |
| | `now` | null | "Hoy" para el chequeo de fechas futuras; null = último timestamp de los datos. **Nunca el reloj del sistema** |
| `framework` | ver [06-framework.md](06-framework.md) | null | Solo journeys educativos |
| `output` | `persist` | `core` | `core` (tablas del contrato) o `full` (también las de detalle) |
| | `history` | true | Escribir historial semanal en `<dir>/history/` (spec 07 §2); una corrida con `sample_pct` no lo escribe |
| | `dir` | `out` | Carpeta de salida |
| | `report_parts` | false | Guardar las piezas de reporte para vistas combinadas |

## 3. Campos derivados (los calcula `load_config`)

| Derivado | Regla |
|---|---|
| `journey_kind` | `goal` si hay meta primaria `reaches_node`; `framework` si hay bloque `framework`; si no `engagement` |
| `structural_nodes` | Unión de `nodes`, `attempt_nodes`, `funnel_nodes` de metas `reaches_node`, nodos de embudos, nodos de `other_terminals` |
| `key_exclude[<meta>]` | Para `reaches_node`: sus nodos de meta, intento y embudo + terminales + Exit. Para `return`: vacío |
| `protected_nodes` | Nodos que nunca caen en "Other": estructurales, `start_at`, `node_flags`, framework |
| `segments_all` | Segmentos de la fuente + `visit_type` |
| `terminals` | Meta primaria (si existe) + `other_terminals` + `Exit site` |

## 4. Validaciones

1. Máximo una meta primaria; si es `reaches_node`, sus `nodes` no pueden estar vacíos.
2. Los nodos de cada embudo deben estar declarados en alguna meta `reaches_node` (`nodes`, `attempt_nodes` o `funnel_nodes`).
3. Nombres reservados: ninguna meta, terminal o etiqueta puede llamarse `state`, `node`, `Start`, `Exit site`, `segment`,
   `segment_value`, `ALL`, `_MISSING`.
4. `path_grouping.max_steps` ≥ 2; umbrales positivos.
5. `framework` exige que sus nodos existan en la config o en los datos (aviso si no aparecen en los datos). Al cargar se valida
   lo que se puede sin datos: etapas y grupos con nodos, `states` que apuntan a etapas existentes y al menos un
   `next_action_node`; el aviso contra los datos lo da el Builder.
6. Claves desconocidas = error (detecta typos).

## 5. Sobreescrituras en la línea de comandos

`--set '<json>'` hace un *deep merge* sobre la config cargada (útil para el harness: `--set '{"run":{"sample_pct":null}}'`).
