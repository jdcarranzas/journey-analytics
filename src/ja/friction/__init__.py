"""Friction: ¿hasta dónde llega la gente y dónde se atasca? (spec 04).

Corre después de Explore sobre las sesiones **del journey** en la ventana (`sessions`) y sus pasos (`runs`), para `ALL`
y para cada grupo de segmento (`ja.friction.groups`). `step_metrics` (core) junta, por página × grupo, las columnas que
agrega cada análisis.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import cast

import polars as pl

from ja.builder import BuildResult
from ja.config import MISSING, Journey
from ja.friction.activity import step_activity
from ja.friction.cost import exploring_arrivals, friction_reading, page_cost
from ja.friction.depth import engagement_depth
from ja.friction.edges import edges, next_steps
from ja.friction.engagement import engagement_by_position, engagement_index
from ja.friction.friction import arrivals, friction_pairs, page_friction
from ja.friction.funnels import funnel_summary
from ja.friction.groups import ALL, SESSION_KEY, Group, journey_groups, per_group
from ja.friction.link_gaps import link_gaps
from ja.friction.loops import loops, pingpong_share, session_friction
from ja.friction.markov import (
    Chain,
    MarkovCheckError,
    Terminals,
    chain_steps,
    check_chain,
    fit_chain,
    journey_terminals,
    markov_absorption,
    observed,
    page_absorption,
)
from ja.friction.markov_path import PathModel, fit_path_model
from ja.friction.network import network, with_reciprocal
from ja.friction.outcome import outcome_summary
from ja.friction.scores import ScoreModels, events_scored
from ja.friction.session_scores import session_scores
from ja.friction.validation import cutoff_of, intent_validation

__all__ = ["FrictionResult", "MarkovCheckError", "run_friction"]


@dataclass
class FrictionResult:
    step_metrics: pl.DataFrame
    outcome_summary: pl.DataFrame
    edges: pl.DataFrame
    link_gaps: pl.DataFrame
    friction_pairs: pl.DataFrame
    loops: pl.DataFrame
    session_friction: pl.DataFrame
    engagement_by_position: pl.DataFrame
    engagement_depth: pl.DataFrame
    markov_absorption: pl.DataFrame
    markov_path_states: pl.DataFrame
    events_scored: pl.DataFrame
    session_scores: pl.DataFrame
    segment_coverage: pl.DataFrame
    funnel_summary: pl.DataFrame | None = None  # solo journeys con `funnels`
    intent_validation: pl.DataFrame | None = None  # solo journeys con meta primaria

    def tables(self) -> dict[str, pl.DataFrame | None]:
        return {
            "step_metrics": self.step_metrics,
            "outcome_summary": self.outcome_summary,
            "funnel_summary": self.funnel_summary,
            "edges": self.edges,
            "link_gaps": self.link_gaps,
            "friction_pairs": self.friction_pairs,
            "loops": self.loops,
            "session_friction": self.session_friction,
            "engagement_by_position": self.engagement_by_position,
            "engagement_depth": self.engagement_depth,
            "markov_absorption": self.markov_absorption,
            "markov_path_states": self.markov_path_states,
            "events_scored": self.events_scored,
            "session_scores": self.session_scores,
            "intent_validation": self.intent_validation,
            "segment_coverage": self.segment_coverage,
        }


@dataclass(frozen=True)
class Context:
    """Lo que necesitan los análisis de un grupo, además de sus sesiones."""

    runs: pl.DataFrame  # pasos de las sesiones de la ventana
    journey: Journey

    def group_runs(self, group: Group) -> pl.DataFrame:
        return self.runs.join(group.keys, on=SESSION_KEY, how="semi")

    def page_steps(self, group: Group) -> pl.DataFrame:
        """`step_metrics` de un grupo: todas sus columnas, una por análisis."""
        runs = self.group_runs(group)
        arr, moves = arrivals(runs), edges(runs)
        activity = step_activity(runs, group.sessions.height, self.structural, self.other_terminals)
        friction = page_friction(arr, self.structural)
        goal = self.primary_goal
        cost = page_cost(exploring_arrivals(arr, group.sessions, self.structural, goal), goal is not None)
        engagement = engagement_index(self.by_position(group), self.skip_in_index)
        steps = (
            activity.join(friction, on="state", how="left")
            .join(cost, on="state", how="left")
            .join(engagement, on="state", how="left")
            .join(next_steps(moves), on="state", how="left")
            .join(page_absorption(self.chain(group)), on="state", how="left")
            .join(network(moves, self.min_transitions), on="state", how="left")
            .sort("state")
        )
        min_sessions = self.journey.config.thresholds.min_page_sessions
        readings = [friction_reading(row, min_sessions) for row in steps.to_dicts()]
        return steps.with_columns(pl.Series("friction_reading", readings, dtype=pl.String))

    def by_position(self, group: Group) -> pl.DataFrame:
        engagement = self.journey.config.engagement
        return engagement_by_position(
            self.group_runs(group), group.sessions, engagement.max_position, engagement.min_position_visits
        )

    def positions(self, group: Group) -> pl.DataFrame:
        """`engagement_by_position`, con los pasos restantes esperados de la página (Markov)."""
        expected = page_absorption(self.chain(group)).select("state", "expected_remaining_steps")
        return (
            self.by_position(group).drop("_observed").join(expected, on="state", how="left").sort("state", "position")
        )

    def chain(self, group: Group) -> Chain:
        """Cadena de Markov del grupo, ya validada contra lo observado."""
        steps = chain_steps(self.group_runs(group), self.terminals)
        chain = fit_chain(steps, self.terminals)
        check_chain(chain, steps, f"{self.journey.config.journey_id}, {group.segment} = {group.value}")
        return chain

    def path_model(self, group: Group) -> PathModel:
        """Cadena con memoria (página previa, página) del grupo."""
        steps = chain_steps(self.group_runs(group), self.terminals)
        return fit_path_model(steps, self.terminals, self.journey.config.thresholds.min_path_visits)

    def score_models(self, group: Group) -> ScoreModels:
        runs = self.group_runs(group)
        friction = page_friction(arrivals(runs), self.structural)
        return ScoreModels(
            path=self.path_model(group),
            pages=page_absorption(self.chain(group)),
            positions=self.by_position(group),
            terminals=self.terminals,
            base_goal=observed(chain_steps(runs, self.terminals), self.terminals)[0],
            base_friction=None if friction.is_empty() else friction["base_friction"][0],
            min_visits=self.journey.config.thresholds.min_path_visits,
        )

    def scored(self, everyone: Group, fitted_on: Group) -> pl.DataFrame:
        """`events_scored` de `everyone` con los modelos ajustados en `fitted_on`, sin las columnas de segmento."""
        goal = self.journey.config.primary_goal()
        nodes = None if goal is None else goal.nodes
        return events_scored(self.group_runs(everyone), self.score_models(fitted_on), nodes, self.structural)

    def validation(self, everyone: Group, data_end: datetime) -> pl.DataFrame | None:
        """`intent_validation`; None sin meta primaria o sin sesiones antes del corte con qué ajustar."""
        if self.primary_goal is None or everyone.sessions.is_empty():
            return None
        last, window = data_end.date(), self.journey.config.analysis.window_days
        first = everyone.sessions["session_start"].dt.date().min() if window is None else last - timedelta(window - 1)
        cutoff = cutoff_of(cast(date, first), last)
        train = Group(
            ALL, f"{ALL} before {cutoff:%Y-%m-%d}", everyone.sessions.filter(pl.col("session_start") < cutoff)
        )
        if train.sessions.is_empty():
            return None
        table = intent_validation(self.scored(everyone, fitted_on=train), everyone.sessions, cutoff)
        return table.select(pl.lit(self.journey.config.journey_id).alias("journey_id"), pl.all())

    def per_session_row(self, table: pl.DataFrame, sessions: pl.DataFrame) -> pl.DataFrame:
        """Tablas sin grupos: `journey_id` al frente y una columna por segmento de la sesión (spec 07 §1.1)."""
        segments = sessions.select([*SESSION_KEY, *self.journey.derived.segments_all])
        tagged = table.join(segments, on=SESSION_KEY, how="left", maintain_order="left")
        return tagged.select(pl.lit(self.journey.config.journey_id).alias("journey_id"), pl.all())

    @property
    def terminals(self) -> Terminals:
        return journey_terminals(self.journey)

    @property
    def not_linkable(self) -> list[str]:
        """Sin huecos de enlace: pasos obligatorios y lo que no es una página (`_MISSING`, el resto del tope)."""
        return [*self.structural, MISSING, self.journey.config.nodes.resolved_other_label()]

    @property
    def min_transitions(self) -> int:
        return self.journey.config.thresholds.min_edge_transitions

    @property
    def skip_in_index(self) -> list[str]:
        """Nodos de inicio fuera del índice de engagement, salvo `include_start_nodes`."""
        config = self.journey.config
        return [] if config.engagement.include_start_nodes else list(config.sessions.start_at)

    @property
    def primary_goal(self) -> str | None:
        goal = self.journey.config.primary_goal()
        return goal.name if goal is not None else None

    @property
    def structural(self) -> list[str]:
        return list(self.journey.derived.structural_nodes)

    @property
    def other_terminals(self) -> list[str]:
        return sorted({n for nodes in self.journey.config.other_terminals.values() for n in nodes})


def run_friction(result: BuildResult, journey: Journey) -> FrictionResult:
    config = journey.config
    sessions = result.window_sessions(config.analysis.window_days)
    ctx = Context(result.runs.join(sessions.select(SESSION_KEY), on=SESSION_KEY, how="semi"), journey)
    groups, coverage = journey_groups(sessions, journey)
    max_position = config.engagement.max_position
    by_session = session_friction(ctx.runs, sessions, ctx.primary_goal)

    def depth_of(g: Group) -> pl.DataFrame:
        multi, share = pingpong_share(by_session.join(g.keys, on=SESSION_KEY, how="semi"))
        return engagement_depth(g.sessions, max_position).with_columns(
            pl.lit(multi, dtype=pl.Int64).alias("multipage_sessions"),
            pl.lit(share, dtype=pl.Float64).alias("pingpong_session_share"),
        )

    analyses: dict[str, Callable[[Group], pl.DataFrame]] = {
        "engagement_depth": depth_of,
        "step_metrics": ctx.page_steps,
        "friction_pairs": lambda g: friction_pairs(arrivals(ctx.group_runs(g))),
        "loops": lambda g: loops(ctx.group_runs(g), g.sessions.height, ctx.structural),
        "engagement_by_position": ctx.positions,
        "edges": lambda g: with_reciprocal(edges(ctx.group_runs(g)), ctx.min_transitions),
        "link_gaps": lambda g: link_gaps(ctx.group_runs(g), g.sessions.height, ctx.not_linkable, config.thresholds),
        "markov_absorption": lambda g: markov_absorption(ctx.chain(g)),
        "markov_path_states": lambda g: ctx.path_model(g).pairs,
        "outcome_summary": lambda g: outcome_summary(g.sessions, ctx.primary_goal is not None),
    }
    if config.funnels:
        analyses["funnel_summary"] = lambda g: funnel_summary(ctx.group_runs(g), config.funnels)
    scored = ctx.scored(groups[0], fitted_on=groups[0])
    tables = {name: per_group(name, groups, coverage, compute) for name, compute in analyses.items()}
    return FrictionResult(
        **tables,
        session_friction=by_session.select(pl.lit(config.journey_id).alias("journey_id"), pl.all()),
        events_scored=ctx.per_session_row(scored, sessions),
        session_scores=ctx.per_session_row(session_scores(scored, sessions, by_session), sessions),
        segment_coverage=coverage.frame(),
        intent_validation=ctx.validation(groups[0], result.context.data_end),
    )
