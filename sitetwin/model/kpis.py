import math

import numpy as np
from scipy.spatial import cKDTree

from sitetwin.config import HUFF_RADIUS_M
from sitetwin.domain import Kpis, check_radius
from sitetwin.geo import as_xy
from sitetwin.model.huff import competing_pull, new_pharmacy_share
from sitetwin.model.need_index import CityModel, nearest_distance


def added_market_share_pct(
    model: CityModel, network_xy: np.ndarray, added_xy: np.ndarray
) -> float | None:
    """Mean Huff market share of the added pharmacies, each against the rest of the network."""
    if not len(added_xy):
        return None
    first_added = len(network_xy) - len(added_xy)
    shares = []
    for k, xy in enumerate(added_xy):
        competitors = np.delete(network_xy, first_added + k, axis=0)
        pairs = cKDTree(xy.reshape(1, 2)).sparse_distance_matrix(
            model.cell_tree, HUFF_RADIUS_M, output_type="ndarray"
        )
        pull = competing_pull(model.cell_tree, competitors)
        shares.append(new_pharmacy_share(pairs, model.residents, pull, 1)[0])
    return float(np.mean(shares))


def network_kpis(
    model: CityModel,
    pharmacy_xy: np.ndarray,
    radius_m: int,
    added_xy: np.ndarray | None = None,
) -> Kpis:
    """Calculate KPI_01-KPI_04 for an existing network plus added pharmacies."""
    radius_m = check_radius(radius_m)

    existing_xy = as_xy(pharmacy_xy)
    additions = as_xy(added_xy)
    network_xy = np.vstack([existing_xy, additions]) if len(additions) else existing_xy

    residents = model.residents
    total = float(residents.sum())

    distance = nearest_distance(model.cell_xy, network_xy)

    pharmacy_count = len(network_xy)

    if pharmacy_count:
        mean_distance = float(np.average(distance, weights=residents)) if total > 0 else 0.0
        residents_per_pharmacy = total / pharmacy_count
    else:
        mean_distance = math.inf if total > 0 else 0.0
        residents_per_pharmacy = math.inf if total > 0 else 0.0

    return Kpis(
        unserved_residents=float(residents[distance > radius_m].sum()),
        mean_distance_m=mean_distance,
        residents_per_pharmacy=residents_per_pharmacy,
        new_market_share_pct=added_market_share_pct(model, network_xy, additions),
    )
