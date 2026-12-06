import h3
import pandas as pd

from sitetwin.config import H3_RESOLUTION
from sitetwin.model.need_index import CityModel

CELL_AREA_KM2 = h3.average_hexagon_area(H3_RESOLUTION, "km^2")


def district_summary(model: CityModel, scored: pd.DataFrame) -> pd.DataFrame:
    """Residents, density, pharmacies and resident-weighted need index per district."""
    cells = model.cells.assign(index=scored["index"].to_numpy())
    cells["weighted"] = cells["index"] * cells.residents
    summary = cells.groupby("district_id").agg(
        residents=("residents", "sum"),
        cells=("h3_index", "size"),
        weighted=("weighted", "sum"),
        mean_index=("index", "mean"),
    )
    nearest_cell = model.cell_tree.query(model.pharmacy_xy)[1] if len(model.pharmacy_xy) else []
    pharmacies = model.cells.district_id.iloc[nearest_cell].value_counts()
    need = summary.weighted / summary.residents.where(summary.residents > 0)
    return pd.DataFrame(
        {
            "residents": summary.residents,
            "density_per_km2": summary.residents / (summary.cells * CELL_AREA_KM2),
            "pharmacies": pharmacies.reindex(summary.index, fill_value=0).astype(int),
            "need_index": need.fillna(summary.mean_index),
        }
    ).rename_axis("district_id")
