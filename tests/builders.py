import numpy as np
import pandas as pd

from sitetwin.config import SOFIA_CENTRE
from sitetwin.data import TwinData
from sitetwin.geo import EARTH_RADIUS_M
from sitetwin.model.need_index import CityModel

METRES_PER_DEGREE_LAT = np.pi * EARTH_RADIUS_M / 180


def north_of_centre(metres: float) -> tuple[float, float]:
    lat, lon = SOFIA_CENTRE
    return lat + metres / METRES_PER_DEGREE_LAT, lon


def city(
    cell_offsets_m: list[float],
    residents: list[float],
    pharmacy_offsets_m: list[float],
    commercial: list[bool] | None = None,
) -> CityModel:
    """A city of cells and pharmacies on a north-south line through the centre."""
    cell_points = [north_of_centre(m) for m in cell_offsets_m]
    cells = pd.DataFrame(
        {
            "h3_index": [f"cell-{i}" for i in range(len(cell_points))],
            "district_id": 1,
            "lat": [p[0] for p in cell_points],
            "lon": [p[1] for p in cell_points],
            "residents": residents,
            "has_stop_300m": False,
            "has_commercial": commercial if commercial is not None else True,
        }
    )
    pharmacy_points = [north_of_centre(m) for m in pharmacy_offsets_m]
    pharmacies = pd.DataFrame(
        {
            "id": range(1, len(pharmacy_points) + 1),
            "name": [f"Pharmacy {i}" for i in range(1, len(pharmacy_points) + 1)],
            "lat": [p[0] for p in pharmacy_points],
            "lon": [p[1] for p in pharmacy_points],
        }
    )
    return CityModel(TwinData(cells=cells, pharmacies=pharmacies))
