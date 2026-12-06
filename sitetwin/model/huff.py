import numpy as np
from scipy.spatial import cKDTree

from sitetwin.config import HUFF_EXPONENT, HUFF_MIN_DISTANCE_M, HUFF_RADIUS_M


def utility(dist: np.ndarray) -> np.ndarray:
    """Huff utility A_j / d^lambda of a pharmacy at ``dist`` metres, with A_j = 1."""
    return np.maximum(dist, HUFF_MIN_DISTANCE_M) ** -HUFF_EXPONENT


def competing_pull(cell_tree: cKDTree, pharmacy_xy: np.ndarray) -> np.ndarray:
    """Summed utility of the pharmacies within the Huff radius of each cell."""
    if not len(pharmacy_xy):
        return np.zeros(cell_tree.n)
    pairs = cell_tree.sparse_distance_matrix(
        cKDTree(pharmacy_xy), HUFF_RADIUS_M, output_type="ndarray"
    )
    return np.bincount(pairs["i"], weights=utility(pairs["v"]), minlength=cell_tree.n)


def new_pharmacy_share(
    pairs: np.ndarray, residents: np.ndarray, pull: np.ndarray, candidates: int
) -> np.ndarray:
    """Market share (%) a new pharmacy would win at each candidate site (KPI_04).

    ``pairs`` holds ``(i, j, v)`` = (candidate, cell, distance) for every cell within the
    Huff radius of a candidate. Expected customers are divided by the residents of those
    cells.
    """
    candidate, cell = pairs["i"], pairs["j"]
    own = utility(pairs["v"])
    patrons = residents[cell] * own / (pull[cell] + own)
    expected = np.bincount(candidate, weights=patrons, minlength=candidates)
    catchment = np.bincount(candidate, weights=residents[cell], minlength=candidates)
    return np.divide(100 * expected, catchment, out=np.zeros(candidates), where=catchment > 0)
