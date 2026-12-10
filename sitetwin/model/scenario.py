import numpy as np
import pandas as pd

from sitetwin.domain import Scenario, ScenarioResult, check_radius
from sitetwin.geo import to_metres
from sitetwin.model.kpis import network_kpis
from sitetwin.model.need_index import CityModel, index_points, nearest_distance, normalise

GAINED = "gained"
LOST = "lost"
UNCHANGED = "unchanged"


def _as_xy(points) -> np.ndarray:
    """Coordinates as an (n, 2) float array, also when empty."""
    return np.asarray(points, dtype=float).reshape(-1, 2)


def kept_xy(model: CityModel, scenario: Scenario) -> np.ndarray:
    """Today's pharmacies in metres, minus the ones ``scenario.removed`` names by id."""
    removed = set(scenario.removed)
    unknown = removed - set(model.pharmacies["id"])
    if unknown:
        raise ValueError(f"unknown pharmacy ids: {sorted(unknown)}")
    keep = ~model.pharmacies["id"].isin(removed).to_numpy()
    return _as_xy(model.pharmacy_xy)[keep]


def added_xy(scenario: Scenario) -> np.ndarray:
    """The scenario's added pharmacies in metres, in the order of ``scenario.added``."""
    return _as_xy(to_metres([p.lat for p in scenario.added], [p.lon for p in scenario.added]))


def network_xy(model: CityModel, scenario: Scenario) -> np.ndarray:
    """Pharmacy coordinates after the scenario: the kept ones first, then the added ones."""
    return np.vstack([kept_xy(model, scenario), added_xy(scenario)])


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
    scenario.radius_m = check_radius(scenario.radius_m)
    baseline_xy = _as_xy(model.pharmacy_xy)
    kept, added = kept_xy(model, scenario), added_xy(scenario)
    return ScenarioResult(
        baseline=network_kpis(model, baseline_xy, scenario.radius_m),
        scenario=network_kpis(model, kept, scenario.radius_m, added),
        cells=cell_state(model, scenario, baseline_xy, np.vstack([kept, added])),
    )
