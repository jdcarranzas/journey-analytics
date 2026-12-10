# 09 · Decisiones de diseño (con su porqué)

Decisiones de método heredadas de la experiencia con este tipo de análisis. Cambiar una requiere un ADR en `docs/adr/`.

| # | Decisión | Por qué |
|---|---|---|
| D01 | Red y Markov usan los nodos originales; la agrupación es solo para rankear rutas | Con muchas páginas casi toda ruta es única; pero la red necesita el detalle |
| D02 | Las páginas chicas se marcan (`low_confidence`), no se fusionan | Evitar ruido sin perder información |
| D03 | `event_id` solo desempata, no ordena | Puede no ser consecutivo |
| D04 | Tiempo en página = segundos al siguiente hit; el reportado solo como respaldo | El reportado suele venir nulo en páginas que no son de salida |
| D05 | `visit_type` lo calcula el motor; el contador de la fuente no se usa | Los contadores de visita de las fuentes suelen repetirse o bajar entre sesiones consecutivas |
| D06 | Sesión = (usuario, sesión) | Un mismo id de sesión puede aparecer con más de un usuario |
| D07 | En metas de conversión, la ruta excluye embudo, intento, terminales y salida | Sin esto el ranking es circular |
| D08 | Ranking por límite inferior de Wilson, con mínimo de sesiones **y** de usuarios | Rutas chicas con suerte no deben encabezar; una ruta con cientos de sesiones de pocos usuarios tampoco |
| D09 | "(funnel only — no discovery)" fuera del ranking y de la tasa base | Es la ausencia de ruta de descubrimiento, no una ruta; convierte alto porque llega con intención |
| D10 | Fricción de ruta por terciles de `loops_per_session` | Umbrales fijos ponían todo en High; terciles de `pct_with_loop` no separan (casi binario) |
| D11 | Crédito de contenido = removal effect renormalizado sin estructurales ni inicio | Los pasos obligatorios tienen removal effect alto por ser obligatorios |
| D12 | `achieved_primary_goal` como segmento extra del retorno | Separar el efecto de lograr la meta del efecto de la ruta |
| D13 | Friction score es una **probabilidad** (volver a una página vista tras llegar), no un índice combinado; las salidas van en drop-off risk | Interpretable, comparable entre journeys, no cuenta las salidas dos veces |
| D14 | Lift de rebote contra la base de visitas que llegan desde **otro** origen | La base con todas las visitas incluye los propios rebotes |
| D15 | Costo de fricción: volver a contenido vs avanzar a contenido nuevo; estructurales fuera de ambos grupos | Comparar contra "entrar al embudo" daba costos mecánicos |
| D16 | La referencia de fricción usa solo páginas de contenido | Muros y formularios inflan la base |
| D17 | Intent score = Markov con memoria (página previa + página) con backoff | Separa mejor que el de primer orden; el de primer orden queda como `intent_score_page` |
| D18 | Todo por segmento (`ALL` + segmentos + `visit_type`) en una sola pasada | Comparar grupos es la pregunta más frecuente |
| D19 | Markov, red y bootstrap se omiten en grupos chicos y se registra en `segment_coverage` | Costo y estabilidad |
| D20 | Toda opción nueva es opcional por config; sin activarla, tablas idénticas | Permite evolucionar sin romper lo validado |
| D21 | Engagement se compara contra la página promedio **en el mismo paso** | El abandono es mucho mayor en los primeros pasos |

## Decisiones nuevas de esta reimplementación (proponer y confirmar)

| # | Propuesta | Por qué | Estado |
|---|---|---|---|
| N01 | Python 3.12 + uv; **Polars** para transformaciones, numpy/scipy para estadística, networkx para la red | Corre en una laptop y en Actions sin JVM; determinista | Aceptado |
| N02 | Salida en parquet por tabla (DuckDB opcional para consultar) | Simple, portable, fácil de comparar | Aceptado |
| N03 | Paquete por etapa: `ja.config`, `ja.builder`, `ja.explore`, `ja.friction`, `ja.paths`, `ja.framework`, `ja.reports`, `ja.harness`; ningún módulo > 400 líneas | Evitar un módulo gigante con responsabilidades mezcladas | Aceptado |
| N04 | Notebooks solo para explorar resultados; la lógica vive en el paquete | Los notebooks no son código de producción | Aceptado |
| N05 | `run.now` y `run_ts` inyectables | Resultados sin depender del reloj | Aceptado |
| N06 | Bootstrap por usuario en vez de por transición | Más honesto con la correlación intra-usuario | Aceptado |
