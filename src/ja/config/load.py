"""Carga de la config: deep merge de `--set`, validación (spec 02 §4) y derivados (spec 02 §3)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from ja.config.models import JourneyConfig

EXIT_SITE = "Exit site"
START = "Start"
MISSING = "_MISSING"
RESERVED_NAMES = frozenset({"state", "node", START, EXIT_SITE, "segment", "segment_value", "ALL", MISSING})
VISIT_TYPE = "visit_type"
SESSION_FLAGS = ("achieved_primary_goal", "attempted")  # columnas de `sessions` que sirven de segmento extra

JourneyKind = Literal["goal", "framework", "engagement"]


class ConfigError(ValueError):
    """Error de config: dice qué campo y por qué."""

    def __init__(self, problems: list[tuple[str, str]]) -> None:
        self.problems = problems
        super().__init__("Config inválida:\n" + "\n".join(f"  - {field}: {reason}" for field, reason in problems))


@dataclass(frozen=True)
class Derived:
    """Campos derivados que usa el resto del motor."""

    journey_kind: JourneyKind
    structural_nodes: tuple[str, ...]
    key_exclude: dict[str, tuple[str, ...]]
    protected_nodes: tuple[str, ...]
    segments_all: tuple[str, ...]
    terminals: dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class Journey:
    config: JourneyConfig
    derived: Derived


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Mezcla `override` sobre `base`: los dicts se mezclan recursivamente; el resto se reemplaza."""
    merged = dict(base)
    for key, value in override.items():
        current = merged.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            merged[key] = deep_merge(current, value)  # pyright: ignore[reportUnknownArgumentType]
        else:
            merged[key] = value
    return merged


def load_config(path: str | Path, overrides: list[dict[str, Any]] | None = None) -> Journey:
    """Lee el JSON, aplica las sobreescrituras en orden y devuelve la config validada con sus derivados."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError([(str(path), f"JSON inválido ({exc.msg}, línea {exc.lineno})")]) from exc
    if not isinstance(raw, dict):
        raise ConfigError([(str(path), "la raíz debe ser un objeto")])
    data: dict[str, Any] = raw  # pyright: ignore[reportUnknownVariableType]
    for override in overrides or []:
        data = deep_merge(data, override)
    return build_journey(data)


def build_journey(data: dict[str, Any]) -> Journey:
    try:
        config = JourneyConfig.model_validate(data)
    except ValidationError as exc:
        problems = [(".".join(str(p) for p in err["loc"]) or "(raíz)", _reason(err)) for err in exc.errors()]
        raise ConfigError(problems) from exc
    problems = validate(config)
    if problems:
        raise ConfigError(problems)
    return Journey(config=config, derived=derive(config))


def _reason(err: Any) -> str:
    if err["type"] == "extra_forbidden":
        return "clave desconocida (¿typo?)"
    if err["type"] == "missing":
        return "campo obligatorio"
    return str(err["msg"])


def validate(config: JourneyConfig) -> list[tuple[str, str]]:
    """Las 6 validaciones de spec 02 §4 (la 6, claves desconocidas, la hace el modelo)."""
    return [
        *_validate_goals(config),
        *_validate_funnels(config),
        *_validate_reserved(config),
        *_validate_numbers(config),
        *_validate_framework(config),
    ]


def _validate_goals(config: JourneyConfig) -> list[tuple[str, str]]:
    problems: list[tuple[str, str]] = []
    primaries = [g for g in config.goals if g.primary]
    if len(primaries) > 1:
        names = ", ".join(g.name for g in primaries)
        problems.append(("goals", f"máximo una meta primaria (hay {len(primaries)}: {names})"))
    seen: set[str] = set()
    for i, goal in enumerate(config.goals):
        field = f"goals[{i}]"
        if goal.name in seen:
            problems.append((f"{field}.name", f"nombre repetido '{goal.name}'"))
        seen.add(goal.name)
        if goal.type == "reaches_node":
            if goal.primary and not goal.nodes:
                problems.append((f"{field}.nodes", "la meta primaria reaches_node necesita al menos un nodo"))
            if goal.to is not None or goal.via is not None:
                problems.append((field, "`to` y `via` solo aplican a metas return"))
        else:
            for name in ("nodes", "attempt_nodes", "funnel_nodes"):
                if getattr(goal, name):
                    problems.append((f"{field}.{name}", "solo aplica a metas reaches_node"))
            if goal.via is not None and goal.via.segment not in config.segments.columns:
                problems.append((f"{field}.via.segment", f"segmento '{goal.via.segment}' no declarado"))
        known = {*config.segments.columns, VISIT_TYPE, *config.sessions.node_flags, *SESSION_FLAGS}
        problems += [
            (f"{field}.extra_segments", f"'{s}' no es un segmento, un flag de nodo ni {' / '.join(SESSION_FLAGS)}")
            for s in goal.extra_segments
            if s not in known
        ]
    return problems


def _validate_funnels(config: JourneyConfig) -> list[tuple[str, str]]:
    declared = {n for g in config.goals_of("reaches_node") for n in (*g.nodes, *g.attempt_nodes, *g.funnel_nodes)}
    problems: list[tuple[str, str]] = []
    for i, funnel in enumerate(config.funnels):
        for part in ("entry", "complete", "interrupt"):
            node = getattr(funnel, part)
            if node is not None and node not in declared:
                problems.append(
                    (
                        f"funnels[{i}].{part}",
                        f"el nodo '{node}' no está declarado en ninguna meta reaches_node",
                    )
                )
    return problems


def _validate_reserved(config: JourneyConfig) -> list[tuple[str, str]]:
    named: list[tuple[str, str]] = []
    for i, goal in enumerate(config.goals):
        named += [(f"goals[{i}].name", goal.name), (f"goals[{i}].label", goal.label)]
    named += [(f"other_terminals.{label}", label) for label in config.other_terminals]
    named += [(f"sessions.node_flags.{flag}", flag) for flag in config.sessions.node_flags]
    named += [(f"segments.{name}", name) for name in config.segments.columns]
    if config.framework is not None:
        fw = config.framework
        labels = [*fw.stages, *fw.lateral, *fw.states, fw.start_state, fw.next_action_state]
        named += [(f"framework.{label}", label) for label in labels]
    return [(field, f"'{value}' es un nombre reservado") for field, value in named if value in RESERVED_NAMES]


def _validate_numbers(config: JourneyConfig) -> list[tuple[str, str]]:
    problems: list[tuple[str, str]] = []
    if config.path_grouping.max_steps < 2:
        problems.append(("path_grouping.max_steps", "debe ser >= 2"))
    for name, value in config.thresholds.model_dump().items():
        if value <= 0:
            problems.append((f"thresholds.{name}", "debe ser positivo"))
    checks: list[tuple[str, float | None]] = [
        ("segments.max_values", config.segments.max_values),
        ("nodes.top_n_by_users", config.nodes.top_n_by_users),
        ("analysis.window_days", config.analysis.window_days),
        ("engagement.max_position", config.engagement.max_position),
        ("engagement.min_position_visits", config.engagement.min_position_visits),
    ]
    problems += [(field, "debe ser positivo") for field, value in checks if value is not None and value <= 0]
    sample = config.run.sample_pct
    if sample is not None and not 0 < sample <= 100:
        problems.append(("run.sample_pct", "debe estar en (0, 100]"))
    if config.run.seed < 0:
        problems.append(("run.seed", "debe ser >= 0"))
    for i, goal in enumerate(config.goals):
        if goal.type == "return" and goal.days <= 0:
            problems.append((f"goals[{i}].days", "debe ser positivo"))
    return problems


def _validate_framework(config: JourneyConfig) -> list[tuple[str, str]]:
    fw = config.framework
    if fw is None:
        return []
    problems: list[tuple[str, str]] = []
    if not fw.stages:
        problems.append(("framework.stages", "debe tener al menos una etapa"))
    for name, nodes in {**fw.stages, **fw.lateral}.items():
        if not nodes:
            problems.append((f"framework.{name}", "la etapa o grupo no tiene nodos"))
    for state, stages in fw.states.items():
        problems += [
            (f"framework.states.{state}", f"la etapa '{s}' no existe en framework.stages")
            for s in stages
            if s not in fw.stages
        ]
    if not fw.next_action_nodes:
        problems.append(("framework.next_action_nodes", "debe tener al menos un nodo"))
    return problems


def _unique(values: list[str]) -> tuple[str, ...]:
    return tuple(sorted(set(values)))


def derive(config: JourneyConfig) -> Derived:
    """Campos derivados de spec 02 §3."""
    reaches = config.goals_of("reaches_node")
    goal_nodes = [n for g in reaches for n in (*g.nodes, *g.attempt_nodes, *g.funnel_nodes)]
    funnel_nodes = [n for f in config.funnels for n in (f.entry, f.complete, f.interrupt) if n is not None]
    terminal_nodes = [n for nodes in config.other_terminals.values() for n in nodes]
    structural = _unique([*goal_nodes, *funnel_nodes, *terminal_nodes])

    key_exclude: dict[str, tuple[str, ...]] = {}
    for goal in config.goals:
        if goal.type == "reaches_node":
            own = [*goal.nodes, *goal.attempt_nodes, *goal.funnel_nodes]
            key_exclude[goal.name] = _unique([*own, *terminal_nodes, EXIT_SITE])
        else:
            key_exclude[goal.name] = ()

    flag_nodes = [n for nodes in config.sessions.node_flags.values() for n in nodes]
    framework_nodes = config.framework.all_nodes() if config.framework else []
    protected = _unique([*structural, *config.sessions.start_at, *flag_nodes, *framework_nodes])

    primary = config.primary_goal()
    if primary is not None:
        kind: JourneyKind = "goal"
    elif config.framework is not None:
        kind = "framework"
    else:
        kind = "engagement"

    terminals: dict[str, tuple[str, ...]] = {}
    if primary is not None:
        terminals[primary.label] = tuple(primary.nodes)
    terminals.update({label: tuple(nodes) for label, nodes in config.other_terminals.items()})
    terminals[EXIT_SITE] = ()

    return Derived(
        journey_kind=kind,
        structural_nodes=structural,
        key_exclude=key_exclude,
        protected_nodes=protected,
        segments_all=(*config.segments.columns, VISIT_TYPE),
        terminals=terminals,
    )
