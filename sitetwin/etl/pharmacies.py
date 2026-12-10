import logging

import geopandas as gpd
import osmnx as ox
from sqlalchemy import Engine

from sitetwin import config
from sitetwin.etl import facilities, sources

log = logging.getLogger(__name__)

PHARMACY_TAGS = {"amenity": "pharmacy"}
OVERPASS_URL = "https://overpass-api.de/api/interpreter"


def fetch_pharmacies(place: str) -> gpd.GeoDataFrame:
    """OSM pharmacies in ``place`` as points in EPSG:4326 with ``source_ref, name``.

    Pharmacies mapped as building outlines are reduced to their centroid.
    """
    gdf = ox.features_from_place(place, tags=PHARMACY_TAGS)
    projected = gdf.to_crs(gdf.estimate_utm_crs())
    gdf["geometry"] = projected.geometry.centroid.to_crs(config.STORAGE_SRID)
    gdf["source_ref"] = [f"{element}/{osm_id}" for element, osm_id in gdf.index]
    gdf["name"] = gdf["name"] if "name" in gdf else None
    return gdf[["source_ref", "name", "geometry"]].reset_index(drop=True)


def run(engine: Engine) -> None:
    """Replace pharmacy rows with OSM pharmacies inside Sofia's district boundaries."""
    boundary_gdf = gpd.read_postgis(
        """
        SELECT ST_UnaryUnion(ST_Collect(geom)) AS geometry
        FROM districts
        """,
        engine,
        geom_col="geometry",
    )
    if boundary_gdf.empty or boundary_gdf.geometry.iloc[0] is None:
        raise RuntimeError(
            "Sofia district boundaries are missing. Run the districts ETL step first."
        )

    boundary = boundary_gdf.geometry.iloc[0]
    features = ox.features_from_polygon(
        boundary,
        PHARMACY_TAGS,
    )

    # Convert OSM features into the project's standard facility format.
    pharmacies = facilities.pharmacies_from_osm(features)

    # Keep only pharmacies whose representative points are inside Sofia.
    points = gpd.GeoSeries(
        gpd.points_from_xy(pharmacies["lon"], pharmacies["lat"]),
        crs=config.STORAGE_SRID,
    )

    pharmacies = pharmacies.loc[points.apply(boundary.covers)].copy()

    count = facilities.load_facilities(
        engine,
        pharmacies,
        sources.OSM_PHARMACIES_DATASET,
        OVERPASS_URL,
        sources.OSM_LICENSE,
    )

    log.info("stored %d pharmacies", count)
