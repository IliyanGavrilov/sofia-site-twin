import numpy as np

from sitetwin.config import SOFIA_CENTRE

EARTH_RADIUS_M = 6_371_000.0


def to_metres(lat, lon) -> np.ndarray:
    """Planar (x, y) in metres around the centre of Sofia, shape (n, 2).

    Equirectangular projection: under 0.3% distance error anywhere in the municipality.
    """
    lat0, lon0 = np.radians(SOFIA_CENTRE)
    lat, lon = np.radians(np.asarray(lat, float)), np.radians(np.asarray(lon, float))
    x = EARTH_RADIUS_M * (lon - lon0) * np.cos(lat0)
    y = EARTH_RADIUS_M * (lat - lat0)
    return np.column_stack([x, y])
