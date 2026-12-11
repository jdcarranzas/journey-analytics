# Journey Analytics

Motor genérico, configurable por JSON, que analiza cómo se mueve la gente por una sección de un sitio web a partir de datos de
navegación a nivel de hit: calidad de datos (Explore), sesiones (Builder), fricción (Friction) y rutas que van con el éxito (Paths).
Corre en local y en GitHub Actions, solo con datos sintéticos.

## Fuente de verdad

- **La especificación está en `docs/spec/`** (empezar por `docs/spec/README.md`). Todo el código se escribe desde ahí.
- Las historias de usuario están en `docs/historias/`. Se trabaja **una historia por rama y por PR**, en el orden de la tanda.
- Si la spec y el código no coinciden, manda la spec; si la spec tiene un `TODO(Juan)` que la historia necesita, **preguntar** (o
  dejar la opción configurable con el default propuesto y decirlo en el PR). No inventar métodos.

## Reglas de clean-room (obligatorias)

- Este repo es una implementación **nueva y propia**. No se copia, porta ni consulta código de ningún otro proyecto.
- **Nunca leer archivos fuera de este repositorio** (ni carpetas hermanas ni superiores), salvo el `CLAUDE.md` general de
  `../CLAUDE.md` que Claude Code carga solo.
- Sin nombres de organizaciones, clientes, productos ni personas en código, datos, docs o commits. Los datos son sintéticos y los
  nombres de página, genéricos ("Detalle", "Buscador", "Muro de login").
- Si una historia parece necesitar algo que no está en la spec, se propone un cambio a la spec primero.

## Stack

Python 3.12 · uv (`uv.lock` versionado) · Polars · numpy/scipy · networkx · pydantic (config) · pytest + hypothesis · ruff ·
pyright (estricto en `src/`). CLI `ja` con typer. Ver `docs/spec/09-decisiones.md` (N01–N06) antes de cambiar el stack.

```
src/ja/
  config/      carga, validación, derivados
  builder/     events, runs, sessions
  explore/     daily, checks, stability, drift, findings
  friction/    activity, friction, engagement, edges, funnels, markov, network, scores
  paths/       routes, entropy, attribution, page_value
  framework/   etapas (journeys educativos)
  reports/     modelo JSON ja-report/1 → HTML
  harness/     synthetic, compare, checks, verifiers
  stats/       wilson, entropy, js, robust_z, auc, bootstrap (funciones puras)
configs/       un JSON por journey sintético
harness/       datos sintéticos, verdad plantada, golden master
docs/spec/     especificación
docs/adr/      decisiones nuevas
docs/historias/ historias de usuario por tanda
```

## Comandos

```bash
uv sync
uv run ruff check . && uv run ruff format --check .
uv run pyright
uv run pytest -q
uv run ja run configs/eventos.json --out out/eventos --now 2026-07-31
uv run ja compare harness/golden/eventos out/eventos     # RESULT: ALL IDENTICAL
```

## Reglas de código

- **Determinismo:** todo `sort` con desempate hasta una llave única; todo azar desde un generador derivado de `run.seed` + nombre
  del análisis; nada depende del reloj (`run.now`, `run_ts` inyectados).
- **Floats entre plataformas:** las columnas que salen de `log`, `exp` o de scipy se redondean a 10 decimales antes de
  guardar. Pueden diferir en el último ulp entre Windows y Linux, y el golden se genera en uno y se compara en el otro.
- **Funciones puras** para la estadística (`ja.stats`), con tests unitarios contra valores calculados a mano.
- Ningún módulo > 400 líneas ni función > 60 líneas (aviso en CI). Si crece, se divide.
- Nombres de columna exactamente como en la spec (inglés). Mensajes de la CLI, docs y comentarios en español.
- Textos que llegan al lector (`headline`, `brief_markdown`, etiquetas de reportes, portafolio) en **inglés**.
- Toda opción nueva es **opcional por config**: sin activarla, el golden master no cambia.
- Todo resultado se redacta como asociación ("va de la mano con"), nunca como causa.

## Definición de terminado (para cada historia)

1. Los criterios de aceptación de la historia se cumplen y tienen test.
2. `ruff`, `pyright` y `pytest` en verde en local y en CI.
3. Golden master: `ALL IDENTICAL`, o el PR explica qué tablas cambian, por qué, y actualiza `harness/golden/`.
4. La spec se actualiza en el mismo PR si la historia la precisó (y se borra el `TODO(Juan)` resuelto).
5. El PR incluye: historia, qué cambió, qué **no** cambió, cómo se validó (comandos y resultado tal cual, también si algo falló).

## CI

`.github/workflows/ci.yml` llama al estándar compartido (`ci-standard`, `python.yml@v1`, perfil **Tool**): hygiene → format →
lint → types → test → regression (`just regression`: golden master + determinismo) → build (`Dockerfile`) → scan → metrics
(`portfolio-metrics.json`). Localmente, `just check` corre lo mismo que las etapas 1–6 (incluye `just regression`).
