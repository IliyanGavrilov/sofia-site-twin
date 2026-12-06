import tempfile
from pathlib import Path

import geopandas as gpd
import h3
from shapely.geometry import Point, Polygon

from sitetwin.config import STORAGE_SRID
from sitetwin.domain import FACTORS, RecommendationResult


def cell_polygon(h3_index: str) -> Polygon:
    return Polygon([(lon, lat) for lat, lon in h3.cell_to_boundary(h3_index)])


def recommendations_geopackage(result: RecommendationResult) -> bytes:
    """The need heatmap and the top picks as a two-layer GeoPackage."""
    heatmap = gpd.GeoDataFrame(
        result.heatmap.drop(columns=["lat", "lon"]),
        geometry=[cell_polygon(c) for c in result.heatmap.h3_index],
        crs=STORAGE_SRID,
    )
    picks = gpd.GeoDataFrame(
        [
            {
                "rank": rank,
                "h3_index": rec.h3_index,
                "need_index": rec.score.index,
                "newly_served": rec.score.newly_served,
                "distance_m": rec.score.distance_m,
                "market_share_pct": rec.score.market_share_pct,
                **{f"{factor}_points": rec.score.contributions[factor] for factor in FACTORS},
            }
            for rank, rec in enumerate(result.top, 1)
        ],
        geometry=[Point(rec.score.location.lon, rec.score.location.lat) for rec in result.top],
        crs=STORAGE_SRID,
    )
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "recommendations.gpkg"
        heatmap.to_file(path, layer="need_index", driver="GPKG")
        picks.to_file(path, layer="recommendations", driver="GPKG")
        return path.read_bytes()
