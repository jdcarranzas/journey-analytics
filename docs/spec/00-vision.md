# 00 · Visión y principios

## Qué es

**Journey Analytics** es un motor genérico que analiza cómo se mueven las personas por una sección de un sitio web a partir de
datos de navegación a nivel de *hit* (cada carga de página o evento). Responde cuatro preguntas, siempre en este orden:

| Etapa | Pregunta | Spec |
|---|---|---|
| **Explore** | ¿Podemos confiar en los datos y quién visita? | [03-explore.md](03-explore.md) |
| **Builder** | ¿Qué pasó en cada sesión? (eventos, pasos, sesiones) | [01-datos-entrada.md](01-datos-entrada.md) |
| **Friction** | ¿Hasta dónde llega la gente y dónde se atasca? | [04-friction.md](04-friction.md) |
| **Paths** | ¿Qué rutas y qué páginas van de la mano con el éxito? | [05-paths.md](05-paths.md) |

**Un motor, un JSON por journey.** El código es el mismo para todos los journeys. Agregar un journey es escribir un archivo de
configuración ([02-configuracion.md](02-configuracion.md)), no código.

## Tipos de journey

No todas las secciones de un sitio tienen una "meta". El tipo decide qué cuenta como éxito y qué número se muestra primero.

| Tipo | Éxito significa… | Pregunta principal | Cómo se decide |
|---|---|---|---|
| **Con meta** | Llegar a una página concreta (p. ej. una confirmación de registro) | ¿Cuántos llegan y por qué rutas? | Hay una meta `reaches_node` marcada como `primary` |
| **Engagement** | Ir más lejos (más pasos) y volver después | ¿Qué páginas hacen que la gente siga y dónde se detiene? | Solo metas `return`, o ninguna |
| **Educativo** | Avanzar por un contenido estructurado en etapas hasta una acción siguiente | ¿La gente pasa de la incertidumbre a una acción informada? | La config trae un bloque `framework` ([06-framework.md](06-framework.md)) |

El motor internamente distingue solo "con meta primaria" y "sin meta primaria". El educativo es un engagement con el marco de
etapas encima.

Los tres comparten: tráfico, calidad de datos, profundidad, fricción, rutas más transitadas y retorno a N días. Cambian el KPI
principal y algunos análisis extra (ver tabla de §1.5 en [07-salidas.md](07-salidas.md)).

## Principios (no negociables)

1. **Asociación, no causa.** Todo resultado se redacta como "va de la mano con", nunca "causa". Un resultado fuerte dice *qué
   probar*, no qué funciona. Los reportes llevan la etiqueta "Descriptive only".
2. **Cada número viene con una comparación** (vs el promedio, vs el periodo anterior, vs el nivel esperado). Un número solo no le
   dice al lector si es bueno o malo.
3. **Cada tasa viene con su intervalo** (95 %). "Por encima de lo normal" significa que **todo el intervalo** está por encima de la
   referencia, no solo el punto.
4. **Las referencias son internas al journey** (la página de contenido típica, la tasa base), nunca metas fijas.
5. **Volumen mínimo antes de nombrar un hallazgo.** Las filas con poco volumen se guardan con `low_confidence = true`, pero no se
   citan como hallazgo.
6. **Determinismo.** Con los mismos datos y la misma config, una corrida produce exactamente las mismas tablas. Todo ordenamiento
   tiene desempate explícito y todo azar usa semilla fija. Ver [08-harness.md](08-harness.md).
7. **Todo cambio de comportamiento es opcional por config.** Sin activar la opción nueva, las tablas deben salir idénticas
   (golden master).
8. **Los pasos obligatorios no son fricción.** Formularios, muros de login, páginas de meta y terminales se reportan aparte.

## Alcance

**Dentro:** motor en Python que corre en una máquina normal y en GitHub Actions; datos sintéticos; tablas en parquet; reportes
HTML autocontenidos y un JSON por reporte; harness de validación.

**Fuera (por ahora):** conectores a almacenes de datos, dashboards externos, orquestación programada, datos reales de cualquier
organización.

## Glosario mínimo

| Término | Definición |
|---|---|
| **Hit** | Una fila de los datos de navegación: alguien cargó una página o hizo algo en ella |
| **Nodo (página)** | Un grupo de URLs tratado como un tipo de página ("Detalle", "Buscador"). En tablas: `state` o `node` |
| **Paso** | Un nodo en el orden de la sesión, tras colapsar repeticiones consecutivas (A→A→A→B = 2 pasos: A, B) |
| **Sesión** | Una visita continua de un visitante |
| **Usuario** | Identificador del visitante en los datos. Sigue a un navegador o dispositivo, no necesariamente a una persona |
| **Camino (path)** | La secuencia completa de pasos de una sesión |
| **Ruta (route)** | Un camino con nodos agrupados y cortado a un máximo de pasos, usado para comparar y rankear ([05-paths.md](05-paths.md)) |
| **Meta** | Un resultado que la config pide medir: `reaches_node` (llegar a una página) o `return` (volver en N días) |
| **Intento** | Empezar el proceso de la meta sin terminarlo (p. ej. abrir el paso 1 del formulario) |
| **Embudo (funnel)** | Secuencia con página de entrada, de completado y opcionalmente de interrupción |
| **Terminal** | Donde termina el journey: la meta primaria, otros terminales declarados ("salió a otra sección") y **Exit site** |
| **Paso estructural** | Página obligatoria por diseño (formularios, muro, meta, terminales). Su ir y volver no es fricción |
| **Página de contenido** | Cualquier página que no es estructural: las que la gente explora mientras decide |
| **Ventana de análisis** | Los últimos `window_days` días de datos, contados desde el último día con datos (no desde hoy) |
