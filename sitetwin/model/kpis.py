import numpy as np

from sitetwin.domain import Kpis
from sitetwin.model.need_index import CityModel


def network_kpis(
    model: CityModel,
    pharmacy_xy: np.ndarray,
    radius_m: int,
    added_xy: np.ndarray | None = None,
) -> Kpis:
    """KPI_01-KPI_04 for ``pharmacy_xy`` plus ``added_xy``; KPI_04 is the added sites' share."""
    raise NotImplementedError("network KPIs are not implemented yet")
