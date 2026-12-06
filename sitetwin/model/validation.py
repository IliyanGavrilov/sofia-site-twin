import numpy as np
import pandas as pd

from sitetwin.domain import Location, Weights
from sitetwin.model.need_index import CityModel, nearest_distance, percentile_rank


def leave_one_out(model: CityModel, radius_m: int, weights: Weights) -> pd.DataFrame:
    """Need index at each pharmacy's site with that pharmacy removed.

    ``percentile`` is the share of cells scoring lower. Removing one pharmacy of a
    cluster leaves no gap, so a sound model puts high only the sites whose
    ``nearest_other_m`` exceeds the radius.
    """
    city = np.sort(model.score_cells(radius_m, weights)["index"].to_numpy())
    rows = []
    for i, pharmacy in model.pharmacies.iterrows():
        others = np.delete(model.pharmacy_xy, i, axis=0)
        score = model.score_location(
            Location(pharmacy.lat, pharmacy.lon), radius_m, weights, pharmacy_xy=others
        )
        rows.append(
            {
                "id": pharmacy.id,
                "name": pharmacy["name"],
                "index": score.index,
                "nearest_other_m": nearest_distance(model.pharmacy_xy[[i]], others)[0],
            }
        )
    result = pd.DataFrame(rows, columns=["id", "name", "index", "nearest_other_m"])
    return result.assign(percentile=100 * percentile_rank(city, result["index"].to_numpy()))
