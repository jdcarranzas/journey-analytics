import hashlib
import json
from datetime import date
from pathlib import Path

import polars as pl
import pytest

from ja.config import load_config
from ja.harness.synthetic import JOURNEYS, SynthOptions, generate_all, generate_journey
from ja.harness.synthetic.specs import all_specs

ROOT = Path(__file__).parents[2]
SYNTHETIC = ROOT / "harness" / "synthetic"
QUALITY_KEYS = {
    "identical_duplicate_rows",
    "null_user_rows",
    "null_session_rows",
    "null_timestamp_rows",
    "unparseable_timestamp_rows",
    "future_timestamp_rows",
    "blank_state_rows",
    "placeholder_state_rows",
    "whitespace_state_rows",
    "case_variant_rows",
    "negative_dwell_rows",
    "dwell_over_1_day_rows",
    "same_second_same_state_rows",
    "event_id_in_multiple_sessions_rows",
    "sessions_with_multiple_users",
    "extra_columns",
}
SMALL = SynthOptions(scale=0.05)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def truth(journey: str) -> dict[str, object]:
    return json.loads((SYNTHETIC / f"{journey}_truth.json").read_text(encoding="utf-8"))


def test_two_runs_same_hash(tmp_path: Path) -> None:
    a = generate_all(tmp_path / "a", SMALL, ("eventos", "portada"))
    b = generate_all(tmp_path / "b", SMALL, ("eventos", "portada"))
    assert [sha(p) for p in a] == [sha(p) for p in b]


def test_seed_and_base_date_can_be_overridden() -> None:
    spec = all_specs()[0]
    frame, _ = generate_journey(spec, SMALL)
    other_seed, _ = generate_journey(spec, SynthOptions(scale=0.05, seed=1))
    moved, moved_truth = generate_journey(spec, SynthOptions(scale=0.05, base_date=date(2025, 1, 6)))
    assert not frame.equals(other_seed)
    first_day = moved.filter(pl.col("ts").str.contains(r"^\d{4}-\d{2}-\d{2} ")).get_column("ts").min()
    assert str(first_day).startswith("2025-01-06")
    assert moved_truth["base_date"] == "2025-01-06"


def test_committed_data_matches_generator(tmp_path: Path) -> None:
    """Los parquet versionados son exactamente los que produce el generador (sin reloj, sin azar global)."""
    for path in generate_all(tmp_path):
        assert sha(path) == sha(SYNTHETIC / path.name), path.name


@pytest.mark.parametrize("journey", JOURNEYS)
def test_size_and_columns_match_config(journey: str) -> None:
    frame = pl.read_parquet(SYNTHETIC / f"{journey}.parquet")
    assert 30_000 <= frame.height <= 150_000
    config = load_config(ROOT / "configs" / f"{journey}.json").config
    expected = {v for v in config.columns.model_dump().values() if v is not None}
    expected |= set(config.segments.columns.values())
    assert expected <= set(frame.columns)
    assert truth(journey)["rows"] == frame.height


@pytest.mark.parametrize("journey", JOURNEYS)
def test_truth_lists_every_quality_problem(journey: str) -> None:
    t = truth(journey)
    quality = t["quality"]
    assert isinstance(quality, dict)
    assert set(quality) == QUALITY_KEYS
    for key, value in quality.items():
        if key.endswith("_rows"):
            assert isinstance(value, int) and value > 0, key
    effects = {e["id"] for e in t["effects"]}  # type: ignore[union-attr]
    assert {
        "friction_with_cost",
        "backtrack_without_cost",
        "drift_week",
        "worse_route",
        "spike_day",
    } <= effects
    assert "missing_day" in effects


def test_goal_journey_has_booster_close_to_double() -> None:
    effects = {e["id"]: e for e in truth("eventos")["effects"]}  # type: ignore[union-attr]
    ratio = effects["goal_booster"]["observed"]["ratio"]
    assert 1.6 <= ratio <= 3.0


def test_quality_counts_are_visible_in_data() -> None:
    frame = pl.read_parquet(SYNTHETIC / "eventos.parquet")
    quality = truth("eventos")["quality"]
    assert isinstance(quality, dict)
    assert frame.height - frame.unique().height == quality["identical_duplicate_rows"]
    assert frame.get_column("visitor_id").null_count() == quality["null_user_rows"]
    assert frame.get_column("visit_id").null_count() == quality["null_session_rows"]
    assert frame.get_column("ts").null_count() == quality["null_timestamp_rows"]
    assert frame.filter(pl.col("seconds_on_page") < 0).height == quality["negative_dwell_rows"]
    days = frame.get_column("ts").str.slice(0, 10)
    assert days.filter(days == "2026-05-12").len() == 0


def test_page_names_are_generic() -> None:
    names = {page for spec in all_specs() for page in spec.transitions}
    assert all(len(name) < 30 for name in names)


# Hash de los parquet commiteados: si un cambio del generador los altera, este test lo hace explícito (y el PR debe
# explicarlo). Generador v4 (JA-24a): solo cambia portada, con un costo de volver que supera el mínimo de 0.5 pasos.
PARQUET_SHA256 = {
    "articulos": "466fa815b5d73b726616ac5a80bb6e9171d2e71b330e5bb74d4c2f052e7644c0",
    "eventos": "bd9d6696341c8ce6e890c4f041cb8f4d86412b85a50a4fd90b75e969bc34ccdc",
    "guia": "1184b33f114c6a650f3427e9de6fbad9d380e40b484a5dc4c536b3d437c998dd",
    "portada": "25844c6da9f78a752924cc462b39758d7e4a8a9c0379f110d4366be38ebb8671",
}


def test_parquet_hashes_are_stable() -> None:
    assert {j: sha(SYNTHETIC / f"{j}.parquet") for j in PARQUET_SHA256} == PARQUET_SHA256


def test_node_cap_matches_each_config() -> None:
    for spec in all_specs():
        config = load_config(ROOT / "configs" / f"{spec.name}.json").config
        assert spec.node_cap == config.nodes.top_n_by_users, spec.name


def test_planted_page_outside_the_cap_fails() -> None:
    from dataclasses import replace

    spec = next(s for s in all_specs() if s.name == "articulos")
    assert spec.drift is not None
    # "Artículo 40" es el menos popular: con un link débil queda fuera del tope de 30 nodos.
    bad = replace(spec, drift=replace(spec.drift, dst="Artículo 40", weight=1))
    with pytest.raises(ValueError, match="Artículo 40"):
        generate_journey(bad, SynthOptions())


def test_missing_day_loses_its_visits(explored_days: dict[str, pl.DataFrame]) -> None:
    for name, daily in explored_days.items():
        anomalous = set(daily.filter(pl.col("is_anomalous"))["date"].to_list())
        assert date(2026, 5, 12) in set(daily.filter(pl.col("is_missing"))["date"].to_list())
        assert date(2026, 5, 13) not in anomalous, name  # antes las visitas del día faltante se corrían a este día
        # guia: el 2026-07-17 tiene sesiones algo más largas (hits z 3.89, sesiones z 1.99). Es azar del generador, no
        # un efecto: queda a la vista (ver el PR de JA-16a).
        extra = {date(2026, 7, 17)} if name == "guia" else set()
        assert anomalous == {date(2026, 6, 17), *extra}, name


@pytest.fixture(scope="module")
def explored_days() -> dict[str, pl.DataFrame]:
    from ja.builder import build, resolve_now
    from ja.explore import run_explore

    out: dict[str, pl.DataFrame] = {}
    for name in JOURNEYS:
        journey = load_config(ROOT / "configs" / f"{name}.json", [{"run": {"now": "2026-07-31"}}])
        out[name] = run_explore(build(journey, resolve_now(journey.config.run.now)), journey).eda_daily
    return out
