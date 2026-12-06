import numpy as np
from scipy.spatial import cKDTree

from sitetwin.config import HUFF_RADIUS_M
from sitetwin.model.huff import competing_pull, new_pharmacy_share


def share_at_origin(cell_xy, residents, pharmacy_xy):
    tree = cKDTree(np.array(cell_xy, float))
    pairs = cKDTree(np.zeros((1, 2))).sparse_distance_matrix(
        tree, HUFF_RADIUS_M, output_type="ndarray"
    )
    pull = competing_pull(tree, np.array(pharmacy_xy, float).reshape(-1, 2))
    return new_pharmacy_share(pairs, np.array(residents, float), pull, 1)[0]


def test_new_pharmacy_without_competitors_takes_everyone():
    assert share_at_origin([[300, 0], [0, 400]], [100, 50], []) == 100


def test_equidistant_competitor_halves_the_share():
    assert np.isclose(share_at_origin([[300, 0]], [100], [[600, 0]]), 50)


def test_competitor_beyond_huff_radius_is_ignored():
    assert share_at_origin([[300, 0]], [100], [[300 + HUFF_RADIUS_M + 1, 0]]) == 100


def test_duplicate_competitors_split_demand_three_ways():
    assert np.isclose(share_at_origin([[300, 0]], [90], [[600, 0], [600, 0]]), 100 / 3)


def test_catchment_without_residents_has_zero_share():
    assert share_at_origin([[300, 0]], [0], [[600, 0]]) == 0
