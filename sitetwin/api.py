import os
from functools import cache

from sitetwin.config import DEFAULT_RADIUS_M, RECOMMENDATION_COUNT
from sitetwin.data import PostgisRepository, Repository
from sitetwin.domain import (
    Location,
    PointScore,
    RecommendationResult,
    Scenario,
    ScenarioResult,
    Weights,
    check_radius,
)
from sitetwin.model import recommend as recommender
from sitetwin.model import scenario as scenarios
from sitetwin.model.need_index import CityModel
from sitetwin.sample import SampleRepository


def repository_from_env() -> Repository:
    """PostGIS by default; the synthetic sample when ``SITETWIN_DATA=sample``."""
    if os.environ.get("SITETWIN_DATA") == "sample":
        return SampleRepository()
    return PostgisRepository()


@cache
def default_model() -> CityModel:
    """The city model, loaded once per process."""
    return CityModel(repository_from_env().load())


def recommend(
    radius_m: int = DEFAULT_RADIUS_M,
    weights: Weights | None = None,
    count: int = RECOMMENDATION_COUNT,
    model: CityModel | None = None,
) -> RecommendationResult:
    """Need-index heatmap and the top ``count`` locations for a new pharmacy."""
    if count < 1:
        raise ValueError(f"count must be positive, got {count}")
    return recommender.recommend(
        model or default_model(), check_radius(radius_m), weights or Weights(), count
    )


def score_location(
    location: Location,
    radius_m: int = DEFAULT_RADIUS_M,
    weights: Weights | None = None,
    model: CityModel | None = None,
) -> PointScore:
    """Need index of a point chosen on the map, with its per-factor breakdown."""
    return (model or default_model()).score_location(
        location, check_radius(radius_m), weights or Weights()
    )


def simulate(scenario: Scenario, model: CityModel | None = None) -> ScenarioResult:
    """Baseline vs scenario KPIs for a what-if change to the pharmacy network."""
    return scenarios.simulate(model or default_model(), scenario)
