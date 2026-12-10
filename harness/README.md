# Harness

Red de seguridad del motor (spec [08](../docs/spec/08-harness.md)).

## Datos sintéticos (`harness/synthetic/`)

```bash
uv run ja synth                       # regenera los 4 parquet y sus _truth.json (semilla y fecha base fijas)
uv run ja synth --seed 7 --base-date 2025-01-06 --out out/synth   # otra semilla / fecha base
```

- Determinista: sin reloj del sistema ni azar global (`rng_for(seed, "synthetic/<journey>")`). Un test regenera todo y
  exige el mismo hash que los archivos versionados.
- `<journey>_truth.json`:
  - `clean`: filas, sesiones y usuarios antes de plantar problemas; empates en el mismo segundo (`same_second_rows`) y
    recargas en el mismo segundo (`same_second_same_state_rows`) de las filas limpias.
  - `quality`: cantidad exacta de cada problema plantado (filas disjuntas): duplicados idénticos, llaves nulas, timestamps
    nulos/ilegibles/futuros, nodos vacíos, placeholders, espacios, variantes de mayúsculas, tiempos negativos y > 1 día,
    `event_id` repetido entre sesiones, una sesión con dos usuarios y columnas extra.
  - `effects`: los efectos de spec 08 §2.1 que tiene el journey, con qué se espera que el motor encuentre y lo observado.
- Los días de pico (2026-06-17) y faltante (2026-05-12) y la semana de deriva (2026-06-29) caen dentro de la ventana de
  90 días que termina el 2026-07-31.
