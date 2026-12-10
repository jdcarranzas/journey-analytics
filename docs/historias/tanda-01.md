# Tanda 01 · Cimientos: esqueleto, config, datos sintéticos, Builder y harness v0

**Objetivo de la tanda:** al cerrarla, `uv run ja run configs/eventos.json` produce `events`, `runs` y `sessions` correctos para
los 4 journeys sintéticos; un verificador independiente lo confirma con 0 diferencias, y CI corre golden master y determinismo.

Orden obligatorio: JA-01 → JA-02 → JA-03 → JA-04 → JA-05 → JA-06 → JA-07 → JA-08 → JA-09.

---

## JA-01 · Esqueleto del repositorio

**Como** desarrollador, **quiero** un repo con herramientas y CI desde el primer commit, **para** que cada historia siguiente
nazca validada.

**Criterios de aceptación**
- [x] Estructura de `CLAUDE.md` (sección Stack) con paquetes vacíos y `__init__.py`.
- [x] `pyproject.toml` con uv, ruff (incluye reglas `I`, `B`, `UP`, `SIM`), pyright estricto en `src/`, pytest con cobertura.
- [x] CLI `ja` con `ja --version` y subcomandos vacíos `run`, `compare`.
- [x] `.github/workflows/ci.yml`: lint → tipos → tests, en Ubuntu con Python 3.12; pasa en verde.
- [x] `.gitignore` excluye `out/`, `*.parquet` fuera de `harness/`, cachés; chequeo en CI que falla si se versiona un archivo > 5 MB.
- [x] Chequeo en CI (aviso) de módulos > 400 líneas.
- [x] `README.md` mínimo: qué es, cómo correr, enlace a `docs/spec/`.

**Fuera de alcance:** cualquier lógica del motor.

---

## JA-02 · Utilidades estadísticas puras (`ja.stats`)

**Como** desarrollador, **quiero** las funciones estadísticas base probadas a mano, **para** que todo el motor use las mismas.

**Criterios de aceptación**
- [x] `wilson(successes, n, z=1.96)` → (low, high); n = 0 devuelve (nan, nan) documentado.
- [x] `entropy_bits(counts)`, `normalized_entropy(counts)`, `paths_for_share(counts, 0.8)`.
- [x] `js_divergence(p, q)` base 2, en [0, 1].
- [x] `robust_z(values, expected)` con MAD escalado 1.4826; MAD = 0 no divide por cero.
- [x] `auc_from_counts(pos_counts, neg_counts)` exacto con empates (Mann-Whitney, rango promedio).
- [x] `rng_for(seed, name)` devuelve un generador derivado estable.
- [x] Tests con valores calculados a mano **y** propiedades con hypothesis (rangos, simetría de JS, invarianza de AUC al reescalar).

**Spec:** 00 (principios 3 y 6), 03 §1, 04 §9.1, 05 §1.

---

## JA-03 · Configuración: carga, validación y derivados

**Como** analista, **quiero** describir un journey solo con un JSON validado, **para** agregar journeys sin tocar código.

**Criterios de aceptación**
- [x] Modelo tipado de todos los bloques y defaults de `docs/spec/02-configuracion.md` §2.
- [x] Derivados de §3 (`journey_kind`, `structural_nodes`, `key_exclude`, `protected_nodes`, `segments_all`, `terminals`).
- [x] Las 6 validaciones de §4, cada una con un test que muestra el mensaje de error (campo y motivo).
- [x] `--set` hace deep merge antes de validar.
- [x] `configs/` con las 4 configs sintéticas (`eventos`, `portada`, `articulos`, `guia`) que validan.
- [x] `ja validate <config>` imprime el tipo de journey y los derivados.

**Spec:** 02 completa, 06 §1. **Depende de:** JA-01.

---

## JA-04 · Generador de datos sintéticos con verdad plantada

**Como** desarrollador, **quiero** datos sintéticos realistas y deterministas, con problemas de calidad y efectos conocidos,
**para** probar el motor sin datos reales y verificar que encuentra lo que está.

**Criterios de aceptación**
- [x] `ja synth --out harness/synthetic` genera los 4 parquet; dos ejecuciones producen archivos con el mismo hash.
- [x] No usa el reloj del sistema; la semilla y la fecha base están en el código y se pueden sobreescribir.
- [x] Incluye **todos** los problemas de calidad de `docs/spec/08-harness.md` §2, cada uno con una cantidad conocida que se
      escribe en `<journey>_truth.json` (p. ej. `"identical_duplicate_rows": 123`).
- [x] Incluye **todos** los efectos plantados de §2.1, descritos en el mismo `_truth.json`.
- [x] Nombres de página genéricos; ningún nombre propio.
- [x] Tamaño: entre 30 k y 150 k hits por journey (rápido en CI, suficiente para los umbrales).
- [x] Test: el parquet tiene las columnas que esperan las configs de JA-03.

**Spec:** 08 §2. **Depende de:** JA-03.

---

## JA-05 · Builder I: ingesta, normalización de nodos y `events`

**Como** analista, **quiero** hits limpios y ordenados con su tiempo en página, **para** construir pasos y sesiones confiables.

**Criterios de aceptación**
- [x] Lectura de la fuente con el mapeo de `columns`; recorte por `date_start`/`date_end`.
- [x] Normalización de `docs/spec/01-datos-entrada.md` §2 (trim, mayúsculas, `_MISSING`, `nodes.map`, tope con `node_ranking`
      y nodos protegidos).
- [x] `events` con todas las columnas de §3; orden timestamp → `order_tiebreak` → `event_id`, partición (usuario, sesión).
- [x] `secs_to_next` y respaldo con el `dwell` reportado; duplicados exactos eliminados.
- [x] Muestreo por usuario (`run.sample_pct`) determinista.
- [x] Tests con casos chicos escritos a mano: empate en el mismo segundo, sesión con dos usuarios, variantes de mayúsculas,
      placeholder, nodo fuera del tope pero protegido.

**Spec:** 01 §1–§3, §6. **Depende de:** JA-03, JA-04.

---

## JA-06 · Builder II: `runs` y `sessions`

**Como** analista, **quiero** pasos y sesiones con revisitas, retornos y tipo de visita, **para** que todos los análisis partan
de la misma base.

**Criterios de aceptación**
- [x] `runs` con las columnas de §4 (colapso de rachas, `prev_run_state` = `Start` en el primero, revisita, ping-pong).
- [x] `sessions` con las columnas de §5.2, incluido `start_at` con `pre_start_node` y `steps_before_start`.
- [x] `visit_type` (new / returning / unknown con los 30 días iniciales).
- [x] `returned_7d/14d/30d` con censura (nulo si y solo si censurada) y retornos dirigidos `to`/`via`.
- [x] Metas `reaches_node`: `outcome__<meta>`, `outcome__<meta>__step`, `achieved_primary_goal`, intento.
- [x] Segmentos de sesión: primer valor no nulo, `unknown`, top 6 + `Other`; `visit_type` como segmento.
- [x] Ventana: el Builder procesa toda la historia; existe la función que filtra sesiones de la ventana para las etapas siguientes.
- [x] Los 6 chequeos internos de §7 corren en cada ejecución y fallan la corrida si no se cumplen.

**Spec:** 01 §4–§7. **Depende de:** JA-05.

---

## JA-07 · Harness v0: `ja run`, `ja compare` y golden master

**Como** desarrollador, **quiero** comparar corridas tabla por tabla, **para** saber si un cambio altera algo sin querer.

**Criterios de aceptación**
- [x] `ja run <config> --out <dir> [--set] [--window] [--now]` escribe `tables/*.parquet`, `run.json` (config efectiva, versión,
      `run_ts`, tiempos por etapa).
- [x] `ja compare a b`: compara esquema y contenido de cada tabla, ordenando por llave; imprime `RESULT: ALL IDENTICAL` o tablas,
      columnas y hasta 5 filas de ejemplo que difieren. Código de salida ≠ 0 si difieren.
- [x] `harness/golden/<journey>/` guarda un hash por tabla (esquema + contenido ordenado) y un resumen de filas; `ja compare`
      acepta un golden como lado `a`.
- [x] Jobs de CI `golden` (4 journeys) y `determinism` (dos corridas seguidas → idénticas).
- [x] Documentado en `harness/README.md` con los comandos típicos.

**Spec:** 08 §1, §3, §5, §6. **Depende de:** JA-06.

---

## JA-08 · Verificador independiente del Builder

**Como** desarrollador, **quiero** una segunda implementación simple del Builder, **para** detectar errores que los tests de la
implementación principal no verían.

**Criterios de aceptación**
- [x] `ja.harness.verifiers.builder`: recalcula `runs` y `sessions` en Python puro (sin Polars ni código de `ja.builder`).
- [x] `ja verify builder <dir>` compara contra las tablas de la corrida: **0 diferencias** en los 4 journeys.
- [x] Los conteos de problemas de calidad de `_truth.json` coinciden con lo que el Builder eliminó o marcó.
- [x] Corre en CI dentro del job `golden`.

**Spec:** 08 §4 (punto 1). **Depende de:** JA-07.

---

## JA-09 · `just check` alineado con el estándar

**Como** desarrollador, **quiero** que `just check` corra lo mismo que las etapas 1–6 del estándar, **para** que lo que pasa en
local pase en CI.

**Criterios de aceptación**
- [x] La receta `check` incluye `regression` (golden + determinismo) después de `test`.
- [x] `harness/README.md` y el `CLAUDE.md` del proyecto dicen que `just check` incluye la regresión.
- [x] CI en verde con `ci-standard@v1`.

**Depende de:** JA-08.

---

## Al cerrar la tanda

- Resumen en el PR de JA-08: qué `TODO(Juan)` quedaron resueltos y cuáles siguen.
- Proponer la tanda 02 (Explore) a partir de `docs/spec/03-explore.md`.
