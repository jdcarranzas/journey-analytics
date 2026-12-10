# Especificación de Journey Analytics

Especificación funcional del motor. Es la **única fuente** para implementarlo: el código se escribe desde aquí.

| # | Documento | Contenido |
|---|---|---|
| 00 | [Visión y principios](00-vision.md) | Qué es, tipos de journey, principios, glosario mínimo |
| 01 | [Datos de entrada y Builder](01-datos-entrada.md) | Contrato de entrada, normalización, `events`, `runs`, `sessions`, retornos, segmentos, ventana |
| 02 | [Configuración](02-configuracion.md) | Esquema JSON, defaults, derivados, validaciones |
| 03 | [Explore](03-explore.md) | Volumen, chequeos de datos con umbrales, estabilidad, deriva, hallazgos |
| 04 | [Friction](04-friction.md) | Profundidad, fricción, engagement, transiciones, embudos, Markov, red, scores |
| 05 | [Paths](05-paths.md) | Rutas, ranking, diversidad, crédito, valor de navegación, retornos |
| 06 | [Marco de etapas](06-framework.md) | Journeys educativos |
| 07 | [Salidas](07-salidas.md) | Tablas, historial, reportes y modelo JSON |
| 08 | [Harness](08-harness.md) | Datos sintéticos, verdad plantada, golden master, verificadores, CI |
| 09 | [Decisiones](09-decisiones.md) | Decisiones de método con su porqué y propuestas nuevas |

Las decisiones abiertas quedaron cerradas el 2026-12-10. Una decisión nueva se registra como ADR en `docs/adr/` y se refleja
aquí en el mismo PR.
