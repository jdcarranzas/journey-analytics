"""Definición de los 4 journeys sintéticos: páginas, entradas, transiciones y efectos plantados.

Los nombres de página son genéricos. `EXIT` en una transición = la sesión termina ahí.
"""

from __future__ import annotations

from dataclasses import dataclass, field

EXIT = "·exit"


@dataclass(frozen=True)
class BounceEffect:
    """Página con ida y vuelta inflada: al llegar desde otra página, vuelve al origen con `p_back`.

    Si `costly`, quien vuelve queda "frustrado": más salida (`exit_factor`) y menos embudo el resto de la sesión.
    """

    page: str
    p_back: float
    costly: bool
    exit_factor: float = 3.0


@dataclass(frozen=True)
class DriftEffect:
    """Durante la semana que empieza en `week_offset` días desde la fecha base, `src` enlaza a `dst`."""

    src: str
    dst: str
    weight: float
    week_offset: int


@dataclass(frozen=True)
class WorseRoute:
    """Ruta muy transitada y poco eficiente.

    Con meta: las sesiones que entran por `route[0]` tienen el embudo multiplicado por `funnel_factor`.
    Sin meta: las sesiones cuya ruta es exactamente `route` vuelven con la probabilidad multiplicada por
    `return_factor`.
    """

    route: tuple[str, ...]
    funnel_factor: float = 1.0
    return_factor: float = 1.0


@dataclass(frozen=True)
class FrameworkEffect:
    """Marco de etapas (v5, solo guia): la acción siguiente (`next_action`) pesa más

    - en toda la sesión que entra por una página de una etapa avanzada (`advanced_entries`), × `entry_factor`;
    - después de pasar por el asistente (`assistant`), × `assistant_factor`.

    `baseline_entry` es la página de la primera etapa contra la que se compara la entrada avanzada.
    """

    next_action: str
    advanced_entries: tuple[str, ...]
    baseline_entry: str
    entry_factor: float
    assistant: str
    assistant_factor: float


@dataclass(frozen=True)
class JourneySpec:
    name: str
    n_users: int
    entries: dict[str, float]
    transitions: dict[str, dict[str, float]]
    funnel_pages: tuple[str, ...] = ()
    goal_pages: tuple[str, ...] = ()
    pre_start: dict[str, float] = field(default_factory=dict[str, float])
    p_pre_start: float = 0.0
    p_skip_start: float = 0.0
    start_page: str | None = None
    booster: str | None = None
    friction: BounceEffect | None = None
    explore: BounceEffect | None = None
    drift: DriftEffect | None = None
    worse: WorseRoute | None = None
    framework: FrameworkEffect | None = None
    slow_pages: tuple[str, ...] = ()
    protected_from_noise: tuple[str, ...] = ()
    node_cap: int | None = None  # el `nodes.top_n_by_users` de su config: las páginas plantadas deben sobrevivirlo

    def planted_pages(self) -> list[str]:
        """Páginas de las que depende algún efecto plantado."""
        pages = [self.booster, self.start_page]
        pages += [e.page for e in (self.friction, self.explore) if e is not None]
        if self.drift is not None:
            pages += [self.drift.src, self.drift.dst]
        if self.worse is not None:
            pages += list(self.worse.route)
        if self.framework is not None:
            fw = self.framework
            pages += [fw.next_action, fw.assistant, fw.baseline_entry, *fw.advanced_entries]
        return sorted({p for p in pages if p is not None})


def _t(**weights: float) -> dict[str, float]:
    return weights


# fmt: off
def _eventos() -> JourneySpec:
    temas = ["Tema: Salud", "Tema: Dinero", "Tema: Ocio"]
    tema_t = {"Detalle": 30, "Calendario": 10, "Guía de requisitos": 4, "Galería": 5, EXIT: 30}
    transitions: dict[str, dict[str, float]] = {
        "Inicio eventos": {
            "Buscador": 20, "Calendario": 15, "Detalle": 15, **dict.fromkeys(temas, 6.0),
            "Guía de requisitos": 5, "Comparador": 6, "Galería": 6, "Mapa de sedes": 4,
            "Preguntas frecuentes": 4, "Portada general": 4, EXIT: 25,
        },
        "Buscador": {"Resultados": 60, "Inicio eventos": 5, EXIT: 15},
        "Resultados": {
            "Detalle": 35, "Buscador": 10, "Comparador": 8, "Galería": 6, "Formulario paso 1": 2, EXIT: 35,
        },
        "Detalle": {
            "Formulario paso 1": 12, "Comparador": 12, "Galería": 12, "Mapa de sedes": 6, "Calendario": 6,
            "Guía de requisitos": 5, "Resultados": 6, "Preguntas frecuentes": 4, "Cuenta": 2, EXIT: 30,
        },
        "Calendario": {"Detalle": 30, "Tema: Salud": 4, "Tema: Ocio": 4, "Galería": 5, EXIT: 30},
        **{tema: dict(tema_t) for tema in temas},
        "Guía de requisitos": {"Formulario paso 1": 13, "Detalle": 15, "Preguntas frecuentes": 8, EXIT: 28},
        "Comparador": {"Detalle": 25, "Formulario paso 1": 5, "Galería": 5, EXIT: 30},
        "Galería": {"Detalle": 30, "Calendario": 10, "Comparador": 5, EXIT: 30},
        "Mapa de sedes": {"Detalle": 20, "Calendario": 5, EXIT: 30},
        "Preguntas frecuentes": {"Formulario paso 1": 10, "Detalle": 10, "Guía de requisitos": 6, EXIT: 40},
        "Formulario paso 1": {"Muro de login": 60, "Formulario paso 2": 15, EXIT: 25},
        "Muro de login": {"Formulario paso 2": 55, "Cuenta": 10, EXIT: 35},
        "Formulario paso 2": {"Confirmación": 70, "Formulario paso 1": 5, EXIT: 25},
        "Confirmación": {"Detalle": 10, "Portada general": 10, EXIT: 80},
        "Portada general": {EXIT: 1},
        "Cuenta": {EXIT: 1},
    }
    entries = _t(**{
        "Inicio eventos": 30, "Buscador": 22, "Detalle": 15, "Calendario": 8, "Tema: Salud": 5,
        "Tema: Dinero": 5, "Tema: Ocio": 4, "Formulario paso 1": 4, "Guía de requisitos": 3,
        "Preguntas frecuentes": 4,
    })
    structural = ("Formulario paso 1", "Muro de login", "Formulario paso 2", "Confirmación")
    return JourneySpec(
        name="eventos",
        n_users=9000,
        entries=entries,
        transitions=transitions,
        funnel_pages=structural,
        goal_pages=("Confirmación",),
        booster="Guía de requisitos",
        friction=BounceEffect("Comparador", p_back=0.45, costly=True),
        explore=BounceEffect("Galería", p_back=0.45, costly=False),
        drift=DriftEffect("Calendario", "Mapa de sedes", weight=40, week_offset=120),
        worse=WorseRoute(("Buscador", "Resultados"), funnel_factor=0.3),
        protected_from_noise=(*structural, "Portada general", "Cuenta"),
    )


def _portada() -> JourneySpec:
    content: dict[str, float] = {
        "Noticias": 18, "Ofertas": 22, "Agenda": 10, "Buscador": 10, "Ayuda": 5, "Perfil": 5,
        "Comparador": 14, "Galería": 8, "Novedades": 4, EXIT: 22,
    }
    transitions: dict[str, dict[str, float]] = {
        "Búsqueda interna": {"Portada": 90, EXIT: 10},
        "Otra sección": {"Portada": 90, "Búsqueda interna": 10, EXIT: 10},
        "Portada": content,
        "Noticias": {"Portada": 20, "Agenda": 10, "Galería": 8, "Novedades": 6, EXIT: 35},
        "Ofertas": {"Detalle de oferta": 18, "Portada": 6, EXIT: 60},
        "Detalle de oferta": {"Ofertas": 25, "Comparador": 10, "Contacto": 6, EXIT: 35},
        "Agenda": {"Noticias": 15, "Portada": 15, "Galería": 6, EXIT: 35},
        "Buscador": {"Resultados": 70, EXIT: 15},
        "Resultados": {"Detalle de oferta": 25, "Noticias": 20, "Buscador": 8, EXIT: 35},
        "Ayuda": {"Contacto": 25, "Portada": 15, EXIT: 40},
        "Contacto": {EXIT: 1},
        "Perfil": {"Portada": 30, EXIT: 40},
        "Comparador": {"Detalle de oferta": 10, "Noticias": 25, EXIT: 30},
        "Galería": {"Noticias": 25, "Agenda": 10, EXIT: 30},
        "Novedades": {"Noticias": 20, "Portada": 15, EXIT: 35},
    }
    return JourneySpec(
        name="portada",
        n_users=8000,
        entries={"Portada": 1},
        transitions=transitions,
        pre_start={"Búsqueda interna": 60, "Otra sección": 40},
        p_pre_start=0.3,
        p_skip_start=0.08,
        start_page="Portada",
        # Sesiones cortas: con el factor 3 de los demás, el costo (−0.37 pasos) no llegaba al mínimo de 0.5. Además,
        # más llegadas a Comparador (IC más angosto) y avanzar lleva sobre todo a Noticias, que sigue (JA-24a).
        friction=BounceEffect("Comparador", p_back=0.45, costly=True, exit_factor=12.0),
        explore=BounceEffect("Galería", p_back=0.45, costly=False),
        drift=DriftEffect("Noticias", "Perfil", weight=40, week_offset=120),
        worse=WorseRoute(("Portada", "Ofertas"), return_factor=0.3),
        protected_from_noise=("Portada",),
    )


def _articulos() -> JourneySpec:
    articles = [f"Artículo {i:02d}" for i in range(1, 41)]
    tags = [f"Etiqueta: {c}" for c in "ABCDEF"]
    popularity = {a: 60.0 / (i + 1) ** 0.9 for i, a in enumerate(articles)}
    transitions: dict[str, dict[str, float]] = {
        "Índice": {**popularity, "Buscador": 12, **dict.fromkeys(tags, 2.0), "Lista de lectura": 6,
                   "Galería": 6, EXIT: 20},
        "Buscador": {"Resultados": 70, EXIT: 15},
        "Resultados": {**{a: w / 2 for a, w in popularity.items()}, "Buscador": 6, EXIT: 130},
        "Autor": {**{a: w / 3 for a, w in popularity.items()}, EXIT: 30},
        "Lista de lectura": {**{a: w / 2 for a, w in popularity.items()}, EXIT: 30},
        "Galería": {**{a: w / 2 for a, w in popularity.items()}, "Índice": 5, EXIT: 30},
    }
    for tag in tags:
        transitions[tag] = {**{a: w / 2 for a, w in popularity.items()}, "Índice": 10, EXIT: 30}
    for i, article in enumerate(articles):
        related = {articles[j]: 7.0 for j in (i - 2, i - 1, i + 1, i + 2) if 0 <= j < len(articles)}
        transitions[article] = {
            "Índice": 25, **related, tags[i % len(tags)]: 6, "Autor": 3, "Lista de lectura": 8, "Galería": 8,
            EXIT: 35,
        }
    entries = {"Índice": 30.0, "Buscador": 25.0, **{a: w / 4 for a, w in popularity.items()}}
    return JourneySpec(
        name="articulos",
        n_users=6600,
        entries=entries,
        transitions=transitions,
        friction=BounceEffect("Lista de lectura", p_back=0.45, costly=True),
        explore=BounceEffect("Galería", p_back=0.45, costly=False),
        # Link nuevo de verdad (Índice no enlazaba a Autor) que mueve ~30 % de sus salidas, como en los otros journeys.
        drift=DriftEffect("Índice", "Autor", weight=150, week_offset=120),
        worse=WorseRoute(("Buscador", "Resultados"), return_factor=0.3),
        protected_from_noise=("Buscador",),
        node_cap=30,
    )


def _guia() -> JourneySpec:
    transitions: dict[str, dict[str, float]] = {
        "Inicio guía": {"Serie: Fundamentos": 35, "Serie: Opciones": 10, "Serie: Noticias": 12,
                        "Serie: Uso diario": 8, "Buscador": 8, "Glosario": 6, "Calculadora": 6, EXIT: 20},
        "Serie: Fundamentos": {"Serie: Opciones": 35, "Glosario": 8, "Calculadora": 6, "Inicio guía": 6,
                               "Asistente": 4, EXIT: 30},
        "Serie: Opciones": {"Serie: Comparar": 30, "Serie: Fundamentos": 8, "Glosario": 6, "Calculadora": 6,
                            "Asistente": 5, EXIT: 30},
        "Serie: Comparar": {"Serie: Siguientes pasos": 30, "Serie: Opciones": 8, "Asistente": 6,
                            "Asesoría": 6, "Calculadora": 6, EXIT: 30},
        "Serie: Siguientes pasos": {"Asesoría": 30, "Serie: Comparar": 6, "Asistente": 6, EXIT: 35},
        "Serie: Uso diario": {"Serie: Fundamentos": 10, "Asistente": 8, "Inicio guía": 8, EXIT: 45},
        "Serie: Noticias": {"Inicio guía": 8, "Serie: Fundamentos": 6, EXIT: 60},
        "Asistente": {"Serie: Opciones": 15, "Serie: Comparar": 10, "Asesoría": 10, EXIT: 40},
        "Asesoría": {"Serie: Siguientes pasos": 5, EXIT: 70},
        "Buscador": {"Serie: Fundamentos": 25, "Serie: Opciones": 20, "Glosario": 10, EXIT: 25},
        "Glosario": {"Serie: Fundamentos": 25, "Serie: Opciones": 15, EXIT: 30},
        "Calculadora": {"Serie: Comparar": 20, "Serie: Opciones": 15, EXIT: 30},
    }
    entries = _t(**{"Inicio guía": 35, "Serie: Fundamentos": 15, "Serie: Opciones": 8,
                    "Serie: Comparar": 4, "Serie: Noticias": 18, "Serie: Uso diario": 8, "Buscador": 6,
                    "Asesoría": 2, "Asistente": 4})
    series = tuple(p for p in transitions if p.startswith("Serie: "))
    return JourneySpec(
        name="guia",
        n_users=9200,
        entries=entries,
        transitions=transitions,
        friction=BounceEffect("Glosario", p_back=0.45, costly=True, exit_factor=10.0),
        explore=BounceEffect("Calculadora", p_back=0.45, costly=False),
        drift=DriftEffect("Inicio guía", "Asistente", weight=40, week_offset=120),
        worse=WorseRoute(("Serie: Noticias",), return_factor=0.3),
        framework=FrameworkEffect(
            next_action="Asesoría",
            advanced_entries=("Serie: Comparar", "Serie: Siguientes pasos"),
            baseline_entry="Serie: Fundamentos",
            entry_factor=2.5,
            assistant="Asistente",
            assistant_factor=2.5,
        ),
        slow_pages=series,
        protected_from_noise=(*series, "Asesoría", "Asistente"),
    )

# fmt: on


def all_specs() -> list[JourneySpec]:
    return [_eventos(), _portada(), _articulos(), _guia()]
