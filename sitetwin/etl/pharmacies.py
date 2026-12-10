import logging

import geopandas as gpd
import osmnx as ox
from sqlalchemy import Engine

from sitetwin import config
from sitetwin.etl import facilities, sources

log = logging.getLogger(__name__)

PHARMACY_TAGS = {"amenity": "pharmacy"}
OVERPASS_URL = "https://overpass-api.de/api/interpreter"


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
    pharmacies = facilities.pharmacies_from_osm(ox.features_from_polygon(boundary, PHARMACY_TAGS))
    points = gpd.GeoSeries(
        gpd.points_from_xy(pharmacies["lon"], pharmacies["lat"]), crs=config.STORAGE_SRID
    )
    pharmacies = pharmacies[points.covered_by(boundary).to_numpy()]
    count = facilities.load_facilities(
        engine,
        pharmacies,
        sources.OSM_PHARMACIES_DATASET,
        OVERPASS_URL,
        sources.OSM_LICENSE,
    )

    log.info("stored %d pharmacies", count)
