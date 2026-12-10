
import math

import numpy as np
from scipy.spatial import cKDTree

from sitetwin.config import HUFF_RADIUS_M
from sitetwin.domain import Kpis, check_radius
from sitetwin.model.need_index import CityModel, nearest_distance


def _as_xy(points: np.ndarray | None) -> np.ndarray:
    """Coordinates as an (n, 2) float array, also when empty."""
    if points is None:
        return np.empty((0, 2), dtype=float)
    return np.asarray(points, dtype=float).reshape(-1, 2)


def _added_market_share_pct(
    model: CityModel,
    network_xy: np.ndarray,
    added_xy: np.ndarray,
    radius_m: int,
) -> float | None:
    """Mean Huff market share of added pharmacies against the rest of the network."""
    if not len(added_xy):
        return None

    first_added = len(network_xy) - len(added_xy)
    shares = []

    for i, location_xy in enumerate(added_xy):
        competitors = np.delete(network_xy, first_added + i, axis=0)

        point_xy = location_xy.reshape(1, 2)
        point_tree = cKDTree(point_xy)
        pairs = point_tree.sparse_distance_matrix(
            model.cell_tree,
            HUFF_RADIUS_M,
            output_type="ndarray",
        )

        raw = model.factors(
            pairs,
            point_xy,
            radius_m,
            competitors,
        )
        shares.append(float(raw["market_share"].iloc[0]))

    return float(np.mean(shares))


def network_kpis(
    model: CityModel,
    pharmacy_xy: np.ndarray,
    radius_m: int,
    added_xy: np.ndarray | None = None,
) -> Kpis:
    """Calculate KPI_01-KPI_04 for an existing network plus added pharmacies."""
    radius_m = check_radius(radius_m)

    existing_xy = _as_xy(pharmacy_xy)
    additions = _as_xy(added_xy)
    network_xy = (
        np.vstack([existing_xy, additions])
        if len(additions)
        else existing_xy
    )

    residents = model.residents
    total = float(residents.sum())

    distance = nearest_distance(model.cell_xy, network_xy)

    pharmacy_count = len(network_xy)

    if pharmacy_count:
        mean_distance = (
            float(np.average(distance, weights=residents))
            if total > 0
            else 0.0
        )
        residents_per_pharmacy = total / pharmacy_count
    else:
        mean_distance = math.inf if total > 0 else 0.0
        residents_per_pharmacy = math.inf if total > 0 else 0.0

    return Kpis(
        unserved_residents=float(residents[distance > radius_m].sum()),
        mean_distance_m=mean_distance,
        residents_per_pharmacy=residents_per_pharmacy,
        new_market_share_pct=_added_market_share_pct(
            model,
            network_xy,
            additions,
            radius_m,
        ),
    )
