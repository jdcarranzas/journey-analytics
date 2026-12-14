"""Modelo tipado de la config de un journey (spec 02 §2). Claves desconocidas = error."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

NAME_PATTERN = r"^[a-z0-9_]+$"
DEFAULT_SEED = 20261210


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SourceConfig(_Strict):
    path: str
    date_start: date | None = None
    date_end: date | None = None


class ColumnsConfig(_Strict):
    user: str
    session: str
    timestamp: str
    node: str
    event_id: str
    order_tiebreak: str | None = None
    dwell: str | None = None
    visit_num: str | None = None


class SegmentsConfig(_Strict):
    """`segments`: `<nombre>: <columna>` más `max_values`. En el JSON van en el mismo objeto."""

    columns: dict[str, str] = {}
    max_values: int = 6

    @model_validator(mode="before")
    @classmethod
    def _split(cls, data: Any) -> Any:
        if isinstance(data, dict) and "columns" not in data:
            raw: dict[str, Any] = dict(data)  # pyright: ignore[reportUnknownArgumentType]
            max_values = raw.pop("max_values", 6)
            result: dict[str, Any] = {"columns": raw, "max_values": max_values}
            return result
        return data  # pyright: ignore[reportUnknownVariableType]


class NodesConfig(_Strict):
    top_n_by_users: int | None = None
    other_label: str | None = None
    case_insensitive: bool = False
    unclassified_values: list[str] = []
    map: dict[str, str] = {}

    def resolved_other_label(self) -> str:
        if self.other_label is not None:
            return self.other_label
        return f"Other (outside top {self.top_n_by_users})"


class ViaConfig(_Strict):
    segment: str
    value: str


class GoalConfig(_Strict):
    name: str = Field(pattern=NAME_PATTERN)
    label: str
    type: Literal["reaches_node", "return"]
    primary: bool = False
    nodes: list[str] = []
    attempt_nodes: list[str] = []
    funnel_nodes: list[str] = []
    days: int = 30
    to: list[str] | None = None
    via: ViaConfig | None = None
    extra_segments: list[str] = []


class FunnelConfig(_Strict):
    name: str
    entry: str
    complete: str
    interrupt: str | None = None


class SessionsConfig(_Strict):
    start_at: list[str] = []
    node_flags: dict[str, list[str]] = {}


class PathGroupingConfig(_Strict):
    map: dict[str, str] = {}
    unmapped_label: str | None = None
    max_steps: int = 6


class ThresholdsConfig(_Strict):
    min_sessions: int = 200
    min_users: int = 100
    min_page_sessions: int = 50
    min_edge_transitions: int = 30
    min_path_visits: int = 30
    min_segment_sessions: int = 1000
    min_bootstrap_sessions: int = 5000
    bootstrap_reps: int = 200
    link_min_lift: float = 2.0
    link_missing_max_share: float = 0.10
    link_linked_min_share: float = 0.30


class EngagementConfig(_Strict):
    max_position: int = 10
    min_position_visits: int = 30
    include_start_nodes: bool = False


class AnalysisConfig(_Strict):
    window_days: int | None = None


class RunConfig(_Strict):
    sample_pct: float | None = None
    seed: int = DEFAULT_SEED
    now: datetime | date | None = None

    @field_validator("now", mode="before")
    @classmethod
    def _date_only(cls, value: Any) -> Any:
        """ "YYYY-MM-DD" es una fecha (todo el día), no la medianoche."""
        if isinstance(value, str) and len(value) == 10:
            return date.fromisoformat(value)
        return value


class FrameworkConfig(_Strict):
    stages: dict[str, list[str]]
    lateral: dict[str, list[str]] = {}
    states: dict[str, list[str]] = {}
    start_state: str
    next_action_state: str
    next_action_nodes: list[str] = []
    assistant_nodes: list[str] = []
    min_read_secs: float = 30
    explore_min_pages: int = 2
    friction_min_backtracks: int = 2
    quick_answer: bool = True

    def all_nodes(self) -> list[str]:
        nodes = [n for group in (*self.stages.values(), *self.lateral.values()) for n in group]
        return [*nodes, *self.next_action_nodes, *self.assistant_nodes]


class OutputConfig(_Strict):
    persist: Literal["core", "full"] = "core"
    history: bool = True
    dir: str = "out"
    report_parts: bool = False


class JourneyConfig(_Strict):
    journey_id: str = Field(pattern=NAME_PATTERN)
    description: str | None = None
    owner: str | None = None
    source: SourceConfig
    columns: ColumnsConfig
    segments: SegmentsConfig = Field(default_factory=SegmentsConfig)
    nodes: NodesConfig = Field(default_factory=NodesConfig)
    goals: list[GoalConfig] = []
    funnels: list[FunnelConfig] = []
    other_terminals: dict[str, list[str]] = {}
    sessions: SessionsConfig = Field(default_factory=SessionsConfig)
    path_grouping: PathGroupingConfig = Field(default_factory=PathGroupingConfig)
    thresholds: ThresholdsConfig = Field(default_factory=ThresholdsConfig)
    engagement: EngagementConfig = Field(default_factory=EngagementConfig)
    analysis: AnalysisConfig = Field(default_factory=AnalysisConfig)
    run: RunConfig = Field(default_factory=RunConfig)
    framework: FrameworkConfig | None = None
    output: OutputConfig = Field(default_factory=OutputConfig)

    def goals_of(self, kind: Literal["reaches_node", "return"]) -> list[GoalConfig]:
        return [g for g in self.goals if g.type == kind]

    def primary_goal(self) -> GoalConfig | None:
        return next((g for g in self.goals if g.primary and g.type == "reaches_node"), None)

    def to_json_dict(self) -> dict[str, Any]:
        """Config efectiva como JSON (con `segments` aplanado como en el archivo)."""
        data = self.model_dump(mode="json")
        data["segments"] = {**self.segments.columns, "max_values": self.segments.max_values}
        return data
