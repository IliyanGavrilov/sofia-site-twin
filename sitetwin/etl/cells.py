import geopandas as gpd
import h3
import numpy as np
import pandas as pd
from shapely import Polygon

from sitetwin import config
from sitetwin.etl.buildings import COMMERCIAL_USES


def h3_indices(lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
    """H3 cell of every lon/lat pair at the twin's resolution (h3 has no vectorised lookup)."""
    return np.array(
        [h3.latlng_to_cell(y, x, config.H3_RESOLUTION) for x, y in zip(lon, lat, strict=True)],
        dtype=object,
    )


def cell_polygon(h3_index: str) -> Polygon:
    """Boundary of an H3 cell in lon/lat order."""
    return Polygon([(lon, lat) for lat, lon in h3.cell_to_boundary(h3_index)])


def cell_centre(h3_index: str) -> tuple[float, float]:
    """Centre of an H3 cell as lon, lat."""
    lat, lon = h3.cell_to_latlng(h3_index)
    return lon, lat


def aggregate_cells(buildings: pd.DataFrame, fallback: pd.DataFrame) -> pd.DataFrame:
    """Residents and commercial flag per built-up cell, indexed by H3 index.

    ``buildings`` needs h3_index, residents_est, use_type; ``fallback`` needs h3_index, residents.
    Cells with neither residents nor commercial buildings are dropped.
    """
    from_buildings = (
        buildings.assign(commercial=buildings["use_type"].isin(COMMERCIAL_USES))
        .groupby("h3_index")
        .agg(residents=("residents_est", "sum"), has_commercial=("commercial", "any"))
    )
    from_fallback = fallback.groupby("h3_index")["residents"].sum().rename("residents_ghs")
    cells = from_buildings.join(from_fallback, how="outer")
    cells["residents"] = cells["residents"].fillna(0.0) + cells.pop("residents_ghs").fillna(0.0)
    cells["has_commercial"] = cells["has_commercial"].fillna(False).astype(bool)
    return cells[(cells["residents"] > 0) | cells["has_commercial"]]


def centre_points(h3_ids: pd.Index) -> gpd.GeoDataFrame:
    """Cell centres as WGS84 points with an ``h3_index`` column."""
    centres = np.array([cell_centre(h) for h in h3_ids]).reshape(-1, 2)
    return gpd.GeoDataFrame(
        {"h3_index": h3_ids},
        geometry=gpd.points_from_xy(centres[:, 0], centres[:, 1]),
        crs=config.STORAGE_SRID,
    )


def districts_of_cells(h3_ids: pd.Index, districts: gpd.GeoDataFrame) -> pd.Series:
    """Id of the district containing each cell centre (null outside), indexed by H3 index."""
    hits = gpd.sjoin(centre_points(h3_ids), districts[["id", "geometry"]], predicate="within")
    hits = hits[~hits.index.duplicated()].set_index("h3_index")["id"]
    return hits.reindex(h3_ids).astype("Int64")


def nearest_districts(h3_ids: pd.Index, districts: gpd.GeoDataFrame) -> pd.Series:
    """Id of the district nearest to each cell centre, indexed by H3 index."""
    points = centre_points(h3_ids).to_crs(config.METRIC_SRID)
    areas = districts[["id", "geometry"]].to_crs(config.METRIC_SRID)
    hits = gpd.sjoin_nearest(points, areas)
    hits = hits[~hits.index.duplicated()].set_index("h3_index")["id"]
    return hits.reindex(h3_ids).astype("Int64")


def build_cells(cells: pd.DataFrame, districts: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Add boundary polygons and the district of each cell centre, or the nearest one.

    Every cell holds a building inside a district, but its centre can fall just outside.
    """
    result = gpd.GeoDataFrame(
        {"h3_index": cells.index.to_numpy()},
        geometry=[cell_polygon(h) for h in cells.index],
        crs=config.STORAGE_SRID,
    )
    inside = districts_of_cells(cells.index, districts)
    outside = inside.index[inside.isna()]
    result["district_id"] = inside.fillna(nearest_districts(outside, districts)).array
    return result.join(cells.reset_index(drop=True)).rename_geometry("geom")
