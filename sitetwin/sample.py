import h3
import numpy as np
import pandas as pd

from sitetwin.config import H3_RESOLUTION, SOFIA_CENTRE
from sitetwin.data import TwinData

RINGS = 12
PHARMACIES = 8
SEED = 2026


class SampleRepository:
    """Deterministic synthetic district around the centre of Sofia, for demos and CI."""

    def load(self) -> TwinData:
        rng = np.random.default_rng(SEED)
        origin = h3.latlng_to_cell(*SOFIA_CENTRE, H3_RESOLUTION)
        indices = sorted(h3.grid_disk(origin, RINGS))
        lat, lon = np.array([h3.cell_to_latlng(c) for c in indices]).T
        dense = np.exp(-((lat - lat.mean() - 0.004) ** 2 + (lon - lon.mean() + 0.006) ** 2) / 2e-5)
        cells = pd.DataFrame(
            {
                "h3_index": indices,
                "district_id": 1,
                "lat": lat,
                "lon": lon,
                "residents": np.round(80 + 900 * dense + rng.gamma(2, 40, len(indices))),
                "has_stop_300m": rng.random(len(indices)) < 0.3,
                "has_commercial": rng.random(len(indices)) < 0.6,
            }
        )
        picks = rng.choice(len(indices), PHARMACIES, replace=False)
        pharmacies = pd.DataFrame(
            {
                "id": np.arange(1, PHARMACIES + 1),
                "name": [f"Pharmacy {i}" for i in range(1, PHARMACIES + 1)],
                "lat": lat[picks],
                "lon": lon[picks],
            }
        )
        return TwinData(cells=cells, pharmacies=pharmacies)
