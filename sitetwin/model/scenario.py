"""What-if scenarios: KPI_01-KPI_04 for today's pharmacy network and for a changed one.

Pure NumPy/pandas on top of ``CityModel``; nothing here touches the database, and a scenario
never changes the model.
"""

import math

import numpy as np
import pandas as pd

from sitetwin.domain import Kpis, Scenario, ScenarioResult, check_radius
from sitetwin.geo import to_metres
from sitetwin.model.need_index import CityModel, index_points, nearest_distance, normalise

GAINED = "gained"
LOST = "lost"
UNCHANGED = "unchanged"


def _as_xy(points) -> np.ndarray:
    """Coordinates as an (n, 2) float array, also when empty."""
    return np.asarray(points, dtype=float).reshape(-1, 2)


def network_xy(model: CityModel, scenario: Scenario) -> np.ndarray:
    """Pharmacy coordinates in metres after the scenario: today's, minus removed, plus added.

    ``scenario.removed`` holds ids from the ``id`` column of today's pharmacies. A pharmacy the
    user added is removed by dropping it from ``scenario.added``, so it needs no id.
    The added pharmacies come last, in the order of ``scenario.added``.
    """
    removed = set(scenario.removed)
    unknown = removed - set(model.pharmacies["id"])
    if unknown:
        raise ValueError(f"unknown pharmacy ids: {sorted(unknown)}")
    keep = ~model.pharmacies["id"].isin(removed).to_numpy()
    existing = _as_xy(model.pharmacy_xy)[keep]
    if not scenario.added:
        return existing
    added = _as_xy(to_metres([p.lat for p in scenario.added], [p.lon for p in scenario.added]))
    return np.vstack([existing, added])


def compute_kpis(
    model: CityModel,
    pharmacy_xy: np.ndarray,
    radius_m: int,
    new_market_share_pct: float | None = None,
) -> Kpis:
    """KPI_01-KPI_03 for a given pharmacy network (KPI_04 is passed in).

    A city without pharmacies has an infinite distance and infinitely many residents per
    pharmacy; callers must be ready for ``math.inf``.
    """
    residents = model.residents
    total = float(residents.sum())
    distance = nearest_distance(model.cell_xy, pharmacy_xy)
    pharmacies = len(pharmacy_xy)
    if pharmacies:
        mean_distance = float(np.average(distance, weights=residents)) if total > 0 else 0.0
        per_pharmacy = total / pharmacies
    else:
        mean_distance = math.inf if total > 0 else 0.0
        per_pharmacy = math.inf if total > 0 else 0.0
    return Kpis(
        unserved_residents=float(residents[distance > radius_m].sum()),
        mean_distance_m=mean_distance,
        residents_per_pharmacy=per_pharmacy,
        new_market_share_pct=new_market_share_pct,
    )


def added_market_share_pct(
    model: CityModel, scenario: Scenario, scenario_xy: np.ndarray
) -> float | None:
    """KPI_04: Huff market share of the added pharmacies, ``None`` if nothing was added.

    Each added pharmacy competes with the rest of the scenario network (including the other
    added ones); with several additions the mean share is reported.
    """
    if not scenario.added:
        return None
    first_added = len(scenario_xy) - len(scenario.added)
    shares = []
    for k, location in enumerate(scenario.added):
        others = np.delete(scenario_xy, first_added + k, axis=0)
        point = model.score_location(location, scenario.radius_m, scenario.weights, others)
        shares.append(point.market_share_pct)
    return float(np.mean(shares))


def cell_state(
    model: CityModel, scenario: Scenario, baseline_xy: np.ndarray, scenario_xy: np.ndarray
) -> pd.DataFrame:
    """Per cell: distances, whether its residents gained or lost a pharmacy, and the index."""
    radius = scenario.radius_m
    before = nearest_distance(model.cell_xy, baseline_xy)
    after = nearest_distance(model.cell_xy, scenario_xy)
    served_before = before <= radius
    served_after = after <= radius
    status = np.select(
        [served_after & ~served_before, served_before & ~served_after],
        [GAINED, LOST],
        default=UNCHANGED,
    )
    reference = model.baseline(radius)
    scenario_raw = model.factors(model.cell_pairs, model.cell_xy, radius, scenario_xy)
    scenario_index = index_points(normalise(scenario_raw, reference), scenario.weights)
    baseline_index = index_points(normalise(reference, reference), scenario.weights)
    return pd.DataFrame(
        {
            "h3_index": model.cells["h3_index"],
            "lat": model.cells["lat"],
            "lon": model.cells["lon"],
            "residents": model.residents,
            "dist_baseline_m": before,
            "dist_scenario_m": after,
            "status": status,
            "index_baseline": baseline_index.sum(axis=1),
            "index_scenario": scenario_index.sum(axis=1),
        }
    )


def simulate(model: CityModel, scenario: Scenario) -> ScenarioResult:
    """Compare today's network (baseline) with the scenario's, by KPI and by cell."""
    scenario.radius_m = check_radius(scenario.radius_m)  # the dataclass is mutable
    baseline_xy = _as_xy(model.pharmacy_xy)
    scenario_xy = network_xy(model, scenario)
    return ScenarioResult(
        baseline=compute_kpis(model, baseline_xy, scenario.radius_m),
        scenario=compute_kpis(
            model,
            scenario_xy,
            scenario.radius_m,
            added_market_share_pct(model, scenario, scenario_xy),
        ),
        cells=cell_state(model, scenario, baseline_xy, scenario_xy),
    )