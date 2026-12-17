# Tanda 08 · Verdad plantada de Friction del marco, tendencias e historial a escala

**Estado:** propuesta, para revisar. Nada de esta tanda se implementa antes de cerrar las decisiones de abajo.

**Objetivo de la tanda:** al cerrarla,

- el tipo **Friction** del marco tiene verdad plantada en guia y se recupera;
- el reporte completo muestra la **serie semanal** de los KPIs desde `history/`;
- "vs the previous week" tiene una lectura que no queda siempre en "about the same" (si D3 lo acepta);
- el historial no crece en costo con cada semana (si D4 lo acepta).

Orden propuesto: JA-56 → JA-57 → JA-58 → JA-59 → JA-60.

Reglas para toda la tanda (siguen las de las anteriores):

- **Golden:** JA-56 cambia solo guia (generador v6). Las demás no cambian ninguna tabla de `tables/` ni ninguna página
  sin historial.
- **Sin dependencias nuevas.**
- **Fuera de alcance:** vista combinada (spec 06 §6), DuckDB (N02), benchmark semanal.

---

## JA-56 · Generador v6: retrocesos entre etapas en guia

**Como** desarrollador, **quiero** que el tipo Friction del marco tenga un efecto plantado, **para** saber que el motor
lo encuentra y no solo que lo calcula.

**Criterios de aceptación**
- [ ] `FrameworkEffect` suma un retroceso plantado: desde una etapa (p. ej. Evaluate) una parte de las visitas vuelve a
      una etapa anterior ≥ `friction_min_backtracks` veces sin avanzar (D1).
- [ ] Solo cambia `guia.parquet`; los otros 3 parquet son iguales (test de hash).
- [ ] `ja verify truth` suma `framework_friction`: `journey_type` Friction en `framework_summary` (`ALL`) con su IC
      entero sobre un mínimo de la spec 08 §2.1 (D1). Verdad plantada 89/89.
- [ ] `ja verify framework` sigue en 0 diferencias.

**Spec:** 06 §3, 08 §2.1. **Depende de:** —.

---

## JA-57 · Serie semanal en el reporte completo

**Como** analista, **quiero** ver cómo se movió cada KPI semana a semana, **para** no depender solo de la última
comparación.

**Criterios de aceptación**
- [ ] El reporte completo de cada etapa suma una sección "Weekly history" cuando `history/` tiene ≥ 2 semanas: un
      gráfico por KPI (valor por `as_of_date`, con su IC si es tasa), cada punto con su `ref` a `prev.<key>`.
- [ ] Sin historial, el reporte completo no cambia (golden `ALL IDENTICAL`).
- [ ] Tests con la secuencia de JA-54: la sección existe, `trace` da 0 problemas y `rebuild-check` pasa.

**Spec:** 07 §2, §4.3. **Depende de:** JA-56 (orden), no de su código.

---

## JA-58 · "Vs the previous week" sobre la última semana (opcional por config)

**Como** lector, **quiero** que la comparación semanal pueda mostrar cambios reales, **para** que no diga siempre
"about the same".

**Criterios de aceptación**
- [ ] Opción `reports.previous_week = "window" | "last_7_days"` (default `window`: el comportamiento actual, golden
      igual) (D3).
- [ ] Con `last_7_days`, las tasas de los KPIs de Friction y del marco se comparan sobre las sesiones que empiezan en
      los últimos 7 días de cada foto, con su Wilson; la regla de "up/down solo si los IC no se tocan" sigue.
- [ ] Tests con datos a mano y con la secuencia de JA-54.

**Spec:** 07 §2, §4.1, 02. **Depende de:** JA-57.

---

## JA-59 · Historial particionado por semana (opcional)

**Como** operador, **quiero** que escribir el historial no tarde más cada semana, **para** correrlo un año sin vigilarlo.

**Criterios de aceptación**
- [ ] Opción `output.history_layout = "single" | "weekly"` (default `single`, golden y `check-history` iguales) (D4).
- [ ] Con `weekly`, cada foto va a `history/<tabla>/week=<lunes>.parquet`; re-correr la semana reemplaza solo su
      archivo; las tablas por sesión siguen en un archivo con merge.
- [ ] `check-history` y "vs the previous week" funcionan con los dos formatos (tests).
- [ ] Medición: tiempo de `history` con 2 y con 20 semanas sintéticas, en el PR.

**Spec:** 07 §2, 02. **Depende de:** JA-58.

---

## JA-60 · `check-history` en guia y cierre

**Como** desarrollador, **quiero** que el historial del marco también tenga red, **para** cambiarlo sin miedo.

**Criterios de aceptación**
- [ ] `just regression` corre `--seq` + `check-history` también en guia (D2), si el tiempo total de `regression` no
      sube más de 20 s.
- [ ] Revisión de las specs 06, 07 y 08 con lo aprendido; propuesta de la tanda 09.

**Spec:** 08 §6. **Depende de:** JA-59.

---

## Decisiones a revisar

- **D1 · Friction plantada.** Propuesta: en guia, un 8 % de las visitas que leen Evaluate vuelve dos veces a Learn sin
  avanzar; recuperado si Friction tiene su IC bajo entero sobre 3 %. ¿Etapa, porcentaje y mínimo?
- **D2 · `--seq` en guia.** La tanda 07 (D10) lo dejó solo en eventos por costo (17 s). ¿Sumar guia (≈ +17 s) o dejarlo
  en un workflow manual?
- **D3 · Base de "vs the previous week".** Hoy compara las ventanas de 90 días (se pisan en 83 días, casi siempre
  "about the same"). ¿Agregar `last_7_days` como opción, cambiar el default, o dejarlo así?
- **D4 · Formato del historial.** ¿Particionar por semana ahora (JA-59) o esperar a tener datos que lo justifiquen?
- **D5 · Etapa de entrada con base chica.** Decide entra con 24 visitas y 100 % de llegada. ¿Basta con la marca `small`
  o se baja el peso de esa etapa en el generador?
