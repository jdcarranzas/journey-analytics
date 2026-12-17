# Tanda 07 · Marco de etapas e historial semanal

**Objetivo de la tanda:** al cerrarla,

- `uv run ja run configs/guia.json` calcula el **marco de etapas** de la spec 06: las columnas de etapa en `sessions`, el
  tipo de journey de cada sesión, las vistas del marco y su página (`reports/framework.json`, `.html` y `_full.html`);
- toda corrida no muestreada con `output.history = true` escribe el **historial semanal** de la spec 07 §2 (foto semanal,
  merge por sesión), y el harness lo verifica con `--seq`, `ja check-history` y `ja check-window`;
- las páginas resumidas muestran, cuando hay una semana anterior en el historial, **"vs the previous week"** (D6 de la
  tanda 06, que quedó para esta tanda).

Orden obligatorio: JA-47a → JA-48 → JA-49 → JA-50 → JA-51 → JA-52 → JA-53 → JA-54 → JA-55.

Reglas que valen para toda la tanda (las de las tandas anteriores siguen):

- **Etapa `framework`** en `ja run`, después de Paths y antes de `reports`, con tiempo propio en `run.json` →
  `timings_secs`. Solo corre en journeys con bloque `framework` (`journey_kind = framework`); en los demás no escribe
  nada y su golden no cambia.
- **Golden:** las historias del marco cambian solo `guia` (D1). Las del historial no cambian ninguna tabla de `tables/`
  ni ninguna página del golden (D5, D8): una corrida sola no tiene semana anterior.
- **Redacción:** una etapa, un modo de asistencia o una visita anterior "van de la mano con" la acción siguiente, nunca
  "hacen que" se llegue. Los cuidados de lectura de la spec 06 §5 van en la página del marco.
- **Sin dependencias nuevas.**
- **Fuera de alcance:** vista combinada y `output.report_parts` (spec 06 §6), DuckDB (N02), benchmark semanal.

---

## JA-47a · Pulido visual de las páginas resumidas (revisión con capturas)

**Como** lector de los reportes, **quiero** páginas sin textos encimados ni etiquetas técnicas, **para** que se puedan mostrar en el
portafolio tal cual.

Revisión hecha con capturas en Chrome a 1300 px de ancho de las tres páginas de `eventos` (2026-12-16).

**Criterios de aceptación**
- [x] **Friction, "Where people get stuck":** la etiqueta ("Possible friction", "Exploring") se encima con el número cuando el nombre
      de la página es largo. La etiqueta va en su propia línea o columna y el número en otra; nada se superpone a ningún ancho
      ≥ 360 px.
- [x] **Paths, "Pages that help":** la columna "Removal effect" parte el intervalo en tres líneas. El intervalo va en una segunda
      línea chica, o la tarjeta pasa a ancho completo.
- [x] **Etiquetas de grupo legibles:** nada de nombres de columna en pantalla (`achieved_primary_goal · 0`). Un mapa único de
      etiquetas en `ja.reports` (p. ej. "Reached the goal: no / yes", "Visit: new / returning", "Device: Mobile"), con test que
      falla si una etiqueta sale cruda.
- [x] **Configs sintéticas con `label` en inglés** para metas y vistas ("Registration", "Comes back within 30 days"), para no
      mezclar idiomas en una misma frase. Los nombres de página de los datos no cambian.
- [x] **Conteos como enteros** ("1", no "1.0") en la data card y en las páginas; plurales correctos ("1 day", "2 days";
      "1 page", sin "(s)").
- [x] **Gráfico de tráfico** con mínimo y máximo del eje vertical rotulados, y leyenda que distinga sesiones y nivel esperado.
- [x] **Capturas en el PR:** las 12 páginas (4 journeys × 3 etapas) a 1300 px y una a 390 px (móvil). Las capturas no se versionan.
- [x] El JSON de las páginas cambia solo en textos y etiquetas; las tablas siguen `ALL IDENTICAL`; `rebuild-check` en verde.

**Spec:** 07 §4. **Depende de:** tanda 06.

---

## JA-48 · Marco I: etapas por sesión

**Como** analista de un journey educativo, **quiero** saber en qué etapa entra cada visita, hasta dónde lee y si retrocede,
**para** medir si la gente avanza de la incertidumbre a una decisión.

**Criterios de aceptación**
- [x] Paquete `ja.framework`. En journeys con `framework`, `sessions` suma `entry_group, entry_stage, max_stage,
      stage_gain, stage_moves_back, read_pages, reached_next_action, next_action_step, consumer_state, assist_mode`
      (spec 06 §2 y §4), con las precisiones de D3.
- [x] Lectura significativa con el tiempo en página del Builder (`secs_to_next`, y el `dwell` reportado solo como
      respaldo, D04); la última página de la visita sin `dwell` no cuenta como lectura.
- [x] Sin `framework`, `sessions` no cambia (golden `ALL IDENTICAL` en eventos, portada y articulos).
- [x] Tests a mano: una visita que entra por lateral, una que salta dos etapas, una que retrocede, una que empieza en la
      acción siguiente (spec 06 §5) y una sin lectura.

**Spec:** 06 §1, §2, §4. **Depende de:** JA-47a.

---

## JA-49 · Marco II: tipo de journey de la sesión

**Como** analista, **quiero** una etiqueta por visita (High-value, Friction, Unresolved, Exploratory, Quick answer), **para**
contar qué clase de visitas tiene el tema.

**Criterios de aceptación**
- [x] `sessions.journey_type` con las reglas de la spec 06 §3, en ese orden (gana la primera), con las precisiones de D4.
- [x] `quick_answer = false` saca la regla Quick answer: esas visitas caen en la siguiente que cumplan (o quedan sin tipo,
      según D4).
- [x] Toda visita del marco tiene exactamente un tipo; las que no tocan el marco quedan nulas.
- [x] Tests a mano: una visita por regla y una que cumple dos (gana la primera).

**Spec:** 06 §3. **Depende de:** JA-48.

---

## JA-50 · Marco III: vistas del marco y verdad plantada

**Como** analista, **quiero** las vistas de la spec 06 §4 por grupo y con su intervalo, **para** compararlas entre
segmentos y saber que el motor encuentra lo que está plantado.

**Criterios de aceptación**
- [x] Tablas de D2 por grupo (`ALL`, segmentos, `visit_type`), registradas en `segment_coverage` con `stage = framework`:
      - sesiones en el marco y su % del total;
      - distribución de `journey_type`, `consumer_state` y `assist_mode`;
      - % que llega a la acción siguiente por etapa de entrada y por modo de asistencia (con % que vuelve);
      - "¿Llegan más lejos cuando vuelven?" (usuarios con más de una visita que no llegaron en la primera).
- [x] Cada tasa con su Wilson; los grupos o categorías bajo `min_segment_sessions` quedan `low_confidence`.
- [x] Generador v5 (solo `guia`, D1) con dos efectos plantados en `guia_truth.json`, y `ja verify truth` los exige:
      - quien entra por una etapa avanzada llega más a la acción siguiente (todo el IC sobre el de la primera etapa);
      - el modo `hybrid` llega más a la acción siguiente que `content` (todo el IC por encima).
- [x] **Verificador independiente** `ja verify framework <dir>` (Python puro, sin código de `ja.framework`): recalcula
      desde `runs` las columnas de JA-48 y JA-49 y las tasas de `ALL`; exige 0 diferencias. `just regression` lo corre
      en guia.
- [x] Golden: cambian las tablas de guia (datos v5) y se agregan las del marco; los otros 3 journeys, `ALL IDENTICAL`.
      La verdad plantada sigue completa (86 + los nuevos).

**Spec:** 06 §4, 08 §2.1, §4. **Depende de:** JA-49.

---

## JA-51 · Página del marco

**Como** analista, **quiero** una página resumida del marco, **para** leer en una vista si la gente avanza.

**Criterios de aceptación**
- [x] `reports/framework.json`, `framework.html` y `framework_full.html` en journeys con `framework` (D9), con el mismo
      modelo, renderer, catálogo y reglas que las otras tres (máx. 4 KPIs, 4 oraciones, 3 tarjetas, pregunta fija).
- [x] KPI común del marco: % que llega a la acción siguiente, con su Wilson y el rango entre etapas de entrada.
- [x] Tarjetas: (1) estados del consumidor y tipos de journey; (2) acción siguiente por etapa de entrada; (3) modos de
      asistencia y "¿llegan más lejos cuando vuelven?".
- [x] Los cuidados de lectura de la spec 06 §5 van como nota (incluida la visita que empieza en la acción siguiente).
- [x] En guia: la página valida, pasa `rebuild-check`, cada número se rastrea a su tabla, entra al golden (D4 de la
      tanda 06) y muestra los dos efectos plantados de JA-50.

**Spec:** 06 §4, §5, 07 §3, §4. **Depende de:** JA-50.

---

## JA-52 · Historial I: foto semanal

**Como** analista, **quiero** que cada corrida semanal guarde su foto sin borrar las anteriores, **para** ver cómo cambian
los números semana a semana.

**Criterios de aceptación**
- [x] Con `output.history = true` y sin `sample_pct`, `ja run` escribe `<out>/history/<tabla>.parquet` para las tablas
      "foto semanal" de la spec 07 §1.2 (más `outcome_summary` y las del marco), con `as_of_date`, `window_start` y
      `window_days` (D5).
- [x] Correr de nuevo la misma semana **reemplaza** su foto (D6); otra semana la **agrega**. `tables/` no cambia.
- [x] Una corrida muestreada o con `history = false` no escribe ni toca `history/`.
- [x] Ninguna tabla temporal queda en la salida, aunque la corrida falle a mitad de la escritura (se escribe a un archivo
      temporal y se renombra).
- [x] Tests: dos semanas → dos fotos; la misma semana dos veces → una; muestreada → sin cambios.

**Spec:** 07 §2, 02 (`output.history`), 01 §6. **Depende de:** JA-51.

---

## JA-53 · Historial II: merge por sesión

**Como** analista, **quiero** que los scores por paso y por sesión se acumulen sin duplicados, **para** usarlos en
tableros con toda la historia.

**Criterios de aceptación**
- [ ] `events_scored` y `session_scores` en `history/` con merge por sesión (spec 07 §2): las sesiones nuevas se agregan,
      las recientes se re-puntúan (D7) y cada sesión aparece una sola vez; `as_of_date` = la corrida que la puntuó.
- [ ] La base (`sessions`, `runs`, `node_ranking`) no va al historial: se sobreescribe en `tables/`.
- [ ] Tests: una sesión re-puntuada cambia su `as_of_date` y no se duplica; una sesión fuera de lo re-puntuado conserva
      su fila.

**Spec:** 07 §2. **Depende de:** JA-52.

---

## JA-54 · Historial en el harness: `--seq`, `check-history` y `check-window`

**Como** desarrollador, **quiero** verificar el historial y la ventana con herramientas propias, **para** cambiar la
escritura sin romper semanas anteriores.

**Criterios de aceptación**
- [ ] `ja run … --seq <archivo.json>`: corre la lista de sobreescrituras una tras otra sobre la misma salida (spec 08 §3).
- [ ] `ja check-history <base> <seq>`: fotos por `as_of_date`, reemplazo al re-correr la misma semana, merge por sesión
      sin duplicados, sin temporales. Salida `RESULT: OK` o la lista de problemas.
- [ ] `ja check-window <dir>`: Explore, Friction, Paths y el marco solo usan sesiones que empiezan en la ventana; el
      Builder, toda la historia.
- [ ] `just regression` corre `--seq` de 3 corridas (semana anterior, actual, actual otra vez) + `check-history` en un
      journey (D10) y `check-window` en los 4.
- [ ] Tests que rompen el historial a propósito (una foto duplicada, una sesión repetida, un temporal) y exigen que
      `check-history` lo detecte.
- [ ] `harness/README.md` y spec 08 §3 y §6 lo dicen.

**Spec:** 08 §3, §6, 07 §2, 01 §6. **Depende de:** JA-53.

---

## JA-55 · "Vs the previous week" en las páginas

**Como** lector, **quiero** que los KPIs digan cómo estaban la semana anterior, **para** saber si algo cambió.

**Criterios de aceptación**
- [ ] Si `history/` tiene una foto de una semana anterior, cada KPI de las 4 páginas resumidas suma a su `sub` el valor
      de esa semana (D8), con su `ref` al historial (`ja.reports.catalog` con tablas de `history/`).
- [ ] Una tasa solo se dice "up" o "down" si los intervalos de las dos semanas no se tocan; si se tocan, "about the
      same as the previous week" (principio 3 de la spec 00).
- [ ] Sin semana anterior (la corrida del golden), las páginas no cambian: golden `ALL IDENTICAL`.
- [ ] Tests con la secuencia de JA-54: la segunda semana muestra la comparación, se rastrea a `history/` y pasa
      `rebuild-check`; `compare-reports` entre una corrida con historial y una sin él muestra solo las piezas de los KPIs.

**Spec:** 07 §2, §4.1, 00 (principios 2 y 3). **Depende de:** JA-54.

---

## Decisiones de la revisión (2026-12-16)

- **D1 · Datos del marco.** Se acepta el generador v5 solo para `guia`, con los dos efectos plantados. Es la misma filosofía del
  resto del proyecto: demostrar que el motor *encuentra* lo que se sembró.
- **D2 · Tablas de las vistas.** Se aceptan `framework_summary` (formato largo) y `framework_returns`; se agregan a la tabla de
  spec 07 §1.2.
- **D3 · Casos borde de las etapas.** Se aceptan las precisiones propuestas; van a spec 06 §2.
- **D4 · Friction del marco.** Se acepta: `stage_moves_back ≥ friction_min_backtracks` y `stage_gain ≤ 0`; toda visita del marco
  tiene un tipo.
- **D5 · Dónde va el historial.** Se acepta `<out>/history/`, aparte de `tables/`. Spec 07 §1.1 y §2 se actualizan: `as_of_date`,
  `window_start` y `window_days` solo existen en el historial.
- **D6 · "La misma semana".** Se acepta: lunes–domingo de `as_of_date`; re-correr la misma semana reemplaza su foto entera.
- **D7 · Re-puntuar.** Se acepta: las sesiones que empiezan dentro de la ventana de la corrida reemplazan su fila.
- **D8 · Vs la semana anterior.** Se acepta: solo KPIs, contra la foto más reciente de una semana anterior; si no hay, no se dice nada.
- **D9 · Pregunta de la página del marco.** Se acepta: "Do people move from uncertainty to an informed decision?".
- **D10 · Costo en CI.** Se acepta: `--seq` + `check-history` solo en `eventos`; `check-window` en los 4.

## Al cerrar la tanda

- Resumen en el PR de JA-55: tipos de journey y estados de guia, los efectos plantados del marco, el historial de la
  secuencia de 3 corridas y el costo en tiempo de cada etapa nueva.
- Revisar con lo aprendido la spec 06 y la 07 §2, y proponer la tanda 08.
