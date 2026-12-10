import copy
import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from ja.cli import app
from ja.config import ConfigError, build_journey, deep_merge, load_config

CONFIGS = Path(__file__).parents[2] / "configs"

BASE: dict[str, Any] = {
    "journey_id": "demo",
    "source": {"path": "x.parquet"},
    "columns": {"user": "u", "session": "s", "timestamp": "t", "node": "n", "event_id": "e"},
    "segments": {"channel": "channel"},
    "goals": [
        {
            "name": "signup",
            "label": "Alta",
            "type": "reaches_node",
            "primary": True,
            "nodes": ["Hecho"],
            "attempt_nodes": ["Paso 1"],
            "funnel_nodes": ["Muro"],
        },
        {"name": "back", "label": "Vuelve", "type": "return", "days": 7},
    ],
    "funnels": [{"name": "f", "entry": "Paso 1", "complete": "Hecho", "interrupt": "Muro"}],
    "other_terminals": {"Fuera": ["Portal"]},
    "sessions": {"start_at": ["Inicio"], "node_flags": {"vio_ayuda": ["Ayuda"]}},
}


def with_changes(**changes: Any) -> dict[str, Any]:
    return deep_merge(copy.deepcopy(BASE), changes)


def problems_of(data: dict[str, Any]) -> list[tuple[str, str]]:
    with pytest.raises(ConfigError) as info:
        build_journey(data)
    return info.value.problems


@pytest.mark.parametrize("name", ["eventos", "portada", "articulos", "guia"])
def test_synthetic_configs_validate(name: str) -> None:
    journey = load_config(CONFIGS / f"{name}.json")
    assert journey.config.journey_id == name


def test_kinds_of_synthetic_configs() -> None:
    kinds = {
        n: load_config(CONFIGS / f"{n}.json").derived.journey_kind for n in ("eventos", "portada", "guia")
    }
    assert kinds == {"eventos": "goal", "portada": "engagement", "guia": "framework"}


def test_defaults() -> None:
    config = build_journey(BASE).config
    assert config.thresholds.min_sessions == 200
    assert config.path_grouping.max_steps == 6
    assert config.segments.max_values == 6
    assert config.output.persist == "core"
    assert config.nodes.resolved_other_label() == "Other (outside top None)"
    assert build_journey(with_changes(nodes={"top_n_by_users": 30})).config.nodes.resolved_other_label() == (
        "Other (outside top 30)"
    )


def test_derived() -> None:
    d = build_journey(BASE).derived
    assert d.journey_kind == "goal"
    assert d.structural_nodes == ("Hecho", "Muro", "Paso 1", "Portal")
    assert d.key_exclude == {"signup": ("Exit site", "Hecho", "Muro", "Paso 1", "Portal"), "back": ()}
    assert d.protected_nodes == ("Ayuda", "Hecho", "Inicio", "Muro", "Paso 1", "Portal")
    assert d.segments_all == ("channel", "visit_type")
    assert d.terminals == {"Alta": ("Hecho",), "Fuera": ("Portal",), "Exit site": ()}


def test_engagement_kind_without_primary() -> None:
    data = with_changes()
    data["goals"] = [BASE["goals"][1]]
    data["funnels"] = []
    d = build_journey(data).derived
    assert d.journey_kind == "engagement"
    assert d.terminals == {"Fuera": ("Portal",), "Exit site": ()}


def test_framework_nodes_are_protected() -> None:
    d = load_config(CONFIGS / "guia.json").derived
    for node in ("Serie: Fundamentos", "Serie: Noticias", "Asesoría", "Asistente"):
        assert node in d.protected_nodes


# --- Las 6 validaciones de spec 02 §4 ---


def test_v1_single_primary() -> None:
    data = with_changes()
    data["goals"][1] = {**data["goals"][0], "name": "otra"}
    assert ("goals", "máximo una meta primaria (hay 2: signup, otra)") in problems_of(data)


def test_v1_primary_needs_nodes() -> None:
    data = with_changes()
    data["goals"][0]["nodes"] = []
    data["funnels"][0]["complete"] = "Paso 1"
    assert problems_of(data) == [
        ("goals[0].nodes", "la meta primaria reaches_node necesita al menos un nodo")
    ]


def test_v2_funnel_nodes_declared() -> None:
    data = with_changes()
    data["funnels"][0]["interrupt"] = "Otra cosa"
    assert problems_of(data) == [
        ("funnels[0].interrupt", "el nodo 'Otra cosa' no está declarado en ninguna meta reaches_node")
    ]


@pytest.mark.parametrize(
    "reserved", ["state", "node", "Start", "Exit site", "segment", "segment_value", "ALL"]
)
def test_v3_reserved_names(reserved: str) -> None:
    data = with_changes()
    data["goals"][1]["label"] = reserved
    assert problems_of(data) == [("goals[1].label", f"'{reserved}' es un nombre reservado")]


def test_v3_reserved_terminal_label() -> None:
    data = with_changes()
    data["other_terminals"] = {"_MISSING": ["Portal"]}
    assert problems_of(data) == [("other_terminals._MISSING", "'_MISSING' es un nombre reservado")]


def test_v4_numbers() -> None:
    data = with_changes(path_grouping={"max_steps": 1}, thresholds={"min_users": 0})
    assert problems_of(data) == [
        ("path_grouping.max_steps", "debe ser >= 2"),
        ("thresholds.min_users", "debe ser positivo"),
    ]


def test_v5_framework_states_reference_stages() -> None:
    data = json.loads((CONFIGS / "guia.json").read_text(encoding="utf-8"))
    data["framework"]["states"]["Confianza"] = ["Evaluar", "Inventada"]
    assert problems_of(data) == [
        ("framework.states.Confianza", "la etapa 'Inventada' no existe en framework.stages")
    ]


def test_v6_unknown_keys() -> None:
    data = with_changes(nodes={"top_n_by_user": 3})
    assert problems_of(data) == [("nodes.top_n_by_user", "clave desconocida (¿typo?)")]


def test_goal_fields_by_type() -> None:
    data = with_changes()
    data["goals"][1]["nodes"] = ["Hecho"]
    data["goals"][1]["via"] = {"segment": "device", "value": "Mobile"}
    assert problems_of(data) == [
        ("goals[1].nodes", "solo aplica a metas reaches_node"),
        ("goals[1].via.segment", "segmento 'device' no declarado"),
    ]


def test_error_message_names_field_and_reason() -> None:
    with pytest.raises(ConfigError, match=r"thresholds\.min_users: debe ser positivo"):
        build_journey(with_changes(thresholds={"min_users": -1}))


# --- --set ---


def test_deep_merge() -> None:
    base = {"a": {"b": 1, "c": {"d": 2}}, "l": [1, 2]}
    merged = deep_merge(base, {"a": {"c": {"e": 3}}, "l": [9]})
    assert merged == {"a": {"b": 1, "c": {"d": 2, "e": 3}}, "l": [9]}
    assert base == {"a": {"b": 1, "c": {"d": 2}}, "l": [1, 2]}


def test_set_merges_before_validating() -> None:
    journey = load_config(
        CONFIGS / "eventos.json", [{"run": {"sample_pct": 10}}, {"analysis": {"window_days": 30}}]
    )
    assert journey.config.run.sample_pct == 10
    assert journey.config.run.seed == 20261210
    assert journey.config.analysis.window_days == 30
    with pytest.raises(ConfigError, match=r"run\.sample_pct"):
        load_config(CONFIGS / "eventos.json", [{"run": {"sample_pct": 0}}])


def test_cli_validate() -> None:
    runner = CliRunner()
    ok = runner.invoke(app, ["validate", str(CONFIGS / "eventos.json")])
    assert ok.exit_code == 0
    assert "journey_kind: goal" in ok.stdout
    assert "structural_nodes" in ok.stdout
    bad = runner.invoke(app, ["validate", str(CONFIGS / "eventos.json"), "--set", '{"typo": 1}'])
    assert bad.exit_code == 2
    assert "typo: clave desconocida" in bad.output


def test_run_now_date_only_is_a_date() -> None:
    from datetime import date, datetime

    assert build_journey(with_changes(run={"now": "2026-07-31"})).config.run.now == date(2026, 7, 31)
    assert build_journey(with_changes(run={"now": "2026-07-31T10:00:00"})).config.run.now == datetime(
        2026, 7, 31, 10
    )
