import logging

import geopandas as gpd
import osmnx as ox
from shapely.geometry import box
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
    """Replace the ``pharmacy`` rows of ``facilities`` with the current OSM pharmacies."""
    lon_min, lat_min, lon_max, lat_max = config.SOFIA_BOUNDS
    features = ox.features_from_polygon(box(lon_min, lat_min, lon_max, lat_max), PHARMACY_TAGS)
    count = facilities.load_facilities(
        engine,
        facilities.pharmacies_from_osm(features),
        sources.OSM_PHARMACIES_DATASET,
        OVERPASS_URL,
        sources.OSM_LICENSE,
    )
    log.info("stored %d pharmacies", count)
