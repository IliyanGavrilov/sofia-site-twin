import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from sitetwin.config import HUFF_RADIUS_M
from sitetwin.data import TwinData
from sitetwin.domain import FACTORS, Location, PointScore, Weights, check_radius
from sitetwin.geo import to_metres
from sitetwin.model.huff import competing_pull, new_pharmacy_share

PERCENTILE_FACTORS = {"unserved", "distance"}
MIN_MAX_FACTORS = {"market_share"}


def nearest_distance(xy: np.ndarray, pharmacy_xy: np.ndarray) -> np.ndarray:
    """Distance from each point to its nearest pharmacy; infinite when there are none."""
    if not len(pharmacy_xy):
        return np.full(len(xy), np.inf)
    return cKDTree(pharmacy_xy).query(xy)[0]


def percentile_rank(reference: np.ndarray, values: np.ndarray) -> np.ndarray:
    """Share of the sorted ``reference`` strictly below each value, scaled to [0, 1]."""
    below = np.searchsorted(reference, values, side="left")
    return np.clip(below / max(len(reference) - 1, 1), 0, 1)


def normalise(raw: pd.DataFrame, reference: pd.DataFrame) -> pd.DataFrame:
    """Map raw factor values to [0, 1] against their distribution over all of Sofia."""
    out = {}
    for factor in FACTORS:
        values = raw[factor].to_numpy(float)
        ref = np.sort(reference[factor].to_numpy(float))
        if factor in PERCENTILE_FACTORS:
            out[factor] = percentile_rank(ref, values)
        elif factor in MIN_MAX_FACTORS:
            span = ref[-1] - ref[0]
            out[factor] = np.clip((values - ref[0]) / span, 0, 1) if span > 0 else 0 * values
        else:
            out[factor] = values
    return pd.DataFrame(out, index=raw.index)


class CityModel:
    """The twin's cells and pharmacies, indexed once for vectorised need-index scoring."""

    def __init__(self, data: TwinData) -> None:
        self.cells = data.cells.reset_index(drop=True)
        self.pharmacies = data.pharmacies.reset_index(drop=True)
        self.residents = self.cells.residents.to_numpy(float)
        self.cell_xy = to_metres(self.cells.lat, self.cells.lon)
        self.cell_tree = cKDTree(self.cell_xy)
        self.cell_pairs = self.cell_tree.sparse_distance_matrix(
            self.cell_tree, HUFF_RADIUS_M, output_type="ndarray"
        )
        self.pharmacy_xy = to_metres(self.pharmacies.lat, self.pharmacies.lon)
        self._baseline: dict[int, pd.DataFrame] = {}

    def factors(
        self,
        pairs: np.ndarray,
        candidate_xy: np.ndarray,
        radius_m: int,
        pharmacy_xy: np.ndarray,
    ) -> pd.DataFrame:
        """Raw factor values for each candidate site.

        ``pairs`` links every candidate ``i`` to each cell ``j`` within the Huff radius.
        """
        candidates = len(candidate_xy)
        unserved = self.residents * (nearest_distance(self.cell_xy, pharmacy_xy) > radius_m)
        near = pairs["v"] <= radius_m
        home = self.cell_tree.query(candidate_xy)[1]
        return pd.DataFrame(
            {
                "unserved": np.bincount(
                    pairs["i"][near], weights=unserved[pairs["j"][near]], minlength=candidates
                ),
                "distance": nearest_distance(candidate_xy, pharmacy_xy),
                "market_share": new_pharmacy_share(
                    pairs, self.residents, competing_pull(self.cell_tree, pharmacy_xy), candidates
                ),
                "transit": self.cells.has_stop_300m.to_numpy(float)[home],
                "commercial": self.cells.has_commercial.to_numpy(float)[home],
            }
        )

    def baseline(self, radius_m: int) -> pd.DataFrame:
        """Raw factors of every cell with today's pharmacies; the normalisation reference."""
        radius_m = check_radius(radius_m)
        if radius_m not in self._baseline:
            self._baseline[radius_m] = self.factors(
                self.cell_pairs, self.cell_xy, radius_m, self.pharmacy_xy
            )
        return self._baseline[radius_m]

    def score_cells(self, radius_m: int, weights: Weights) -> pd.DataFrame:
        """Need index of every cell with raw factors and per-factor contributions."""
        raw = self.baseline(radius_m)
        contributions = index_points(normalise(raw, raw), weights)
        return pd.concat(
            [self.cells[["h3_index", "lat", "lon"]], raw, contributions], axis=1
        ).assign(index=contributions.sum(axis=1))

    def score_location(
        self,
        location: Location,
        radius_m: int,
        weights: Weights,
        pharmacy_xy: np.ndarray | None = None,
    ) -> PointScore:
        """Need index at any point, normalised against today's city-wide distribution."""
        xy = to_metres([location.lat], [location.lon])
        pairs = cKDTree(xy).sparse_distance_matrix(
            self.cell_tree, HUFF_RADIUS_M, output_type="ndarray"
        )
        pharmacies = self.pharmacy_xy if pharmacy_xy is None else pharmacy_xy
        raw = self.factors(pairs, xy, radius_m, pharmacies)
        contributions = index_points(normalise(raw, self.baseline(radius_m)), weights)
        return point_score(location, raw.iloc[0], contributions.iloc[0])


def index_points(normalised: pd.DataFrame, weights: Weights) -> pd.DataFrame:
    """Each factor's contribution to the 0-100 index."""
    shares = weights.normalised()
    return pd.DataFrame(
        {f"{factor}_points": 100 * shares[factor] * normalised[factor] for factor in FACTORS},
        index=normalised.index,
    )


def point_score(location: Location, raw: pd.Series, contributions: pd.Series) -> PointScore:
    return PointScore(
        location=location,
        index=float(contributions.sum()),
        contributions={factor: float(contributions[f"{factor}_points"]) for factor in FACTORS},
        newly_served=float(raw["unserved"]),
        distance_m=float(raw["distance"]),
        market_share_pct=float(raw["market_share"]),
    )
