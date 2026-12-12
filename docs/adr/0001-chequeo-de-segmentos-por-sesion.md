# 0001 · Chequeo de segmentos por sesión, no por hit

- **Estado:** aceptada (2026-12-11, revisión de la tanda 03, D4). Implementada en JA-16b.

## Contexto

La data card medía `null_<segmento>_pct` por hit, con umbral warn / fail de 1 % / 5 %. En los 4 journeys sintéticos
`null_channel_pct` salía entre 32 % y 39 %, en `critical`, y era el primer hallazgo de cada brief.

El Builder no usa el valor por hit: la sesión toma el **primer valor no nulo** de cada segmento (spec 01 §5.6), y solo
queda `unknown` si ningún hit lo trae. Un hit sin canal no cambia ningún resultado si otro hit de la visita sí lo tiene.
La alerta medía la forma de la fuente, no un problema de los resultados.

## Decisión

- `null_<segmento>_pct` (por hit) sigue en la data card, pero como `info`: describe la fuente.
- Chequeo nuevo **`sessions_without_<segmento>_pct`**: % de las sesiones del journey en la ventana sin ningún valor del
  segmento (quedan `unknown`), con warn / fail de 1 % / 5 %. Va en la sección `quality`, así que dispara el hallazgo
  genérico de chequeos.

## Alternativas

- **Umbral por journey** (bloque `explore.thresholds`, D3 de la tanda 02): esconde la alerta en estos datos, pero mide
  lo mismo. Con datos reales donde el segmento sí falte por sesión, el umbral subido taparía el problema.
- **Dejarlo como estaba:** un `critical` que no afecta los resultados entrena a ignorar la data card.

## Consecuencias

- En los sintéticos, `sessions_without_channel_pct` queda entre 1.2 % y 1.7 % (`warn`) y ya no hay hallazgo crítico
  de canal. `sessions_without_device_pct` = 0.
- Spec 03 §2 y `ja.explore.thresholds` cambian juntos (el test de concordancia los compara).
- Golden: cambian `eda_data_card`, `eda_findings` y `eda_summary`.
