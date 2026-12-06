import logging

import geopandas as gpd
import pandas as pd

from sitetwin import config
from sitetwin.etl import sources
from sitetwin.etl.geometry import area_m2

log = logging.getLogger(__name__)

BUILDING_LAYER = "multipolygons"
BUILDING_FILTER = "building IS NOT NULL"
STREET_TAG = r'"addr:street"=>"([^"]*)"'
NUMBER_TAG = r'"addr:housenumber"=>"([^"]*)"'
LEVELS_TAG = r'"building:levels"=>"(\d+)"'
FOOTPRINT_COLUMNS = ["source_ref", "building", "levels", "address", "area_m2", "geometry"]


def largest_polygons(geometry: gpd.GeoSeries) -> gpd.GeoSeries:
    """Reduce MultiPolygons to their largest part, keeping the original index."""
    parts = geometry.explode(index_parts=False)
    order = area_m2(parts).sort_values()
    return parts.loc[order.index].groupby(level=0).last().reindex(geometry.index)


def join_address(street: pd.Series, number: pd.Series) -> pd.Series:
    """Street plus house number, the street alone without a number, null without a street."""
    return (street + " " + number.fillna("")).str.strip().where(street.notna())


def source_refs(osm_id: pd.Series, osm_way_id: pd.Series) -> pd.Series:
    """OSM element reference: ``way/<id>`` for closed ways, ``relation/<id>`` otherwise."""
    return ("way/" + osm_way_id.astype("string")).fillna("relation/" + osm_id.astype("string"))


def to_footprints(buildings: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """OSM building multipolygons as single polygons with tags, address and metric area."""
    tags = buildings["other_tags"].fillna("")
    geometry = largest_polygons(buildings.geometry)
    return gpd.GeoDataFrame(
        {
            "source_ref": source_refs(buildings["osm_id"], buildings["osm_way_id"]),
            "building": buildings["building"],
            "levels": pd.to_numeric(tags.str.extract(LEVELS_TAG)[0]),
            "address": join_address(
                tags.str.extract(STREET_TAG)[0], tags.str.extract(NUMBER_TAG)[0]
            ),
            "area_m2": area_m2(geometry),
        },
        geometry=geometry,
        crs=config.STORAGE_SRID,
    ).reset_index(drop=True)


def read_footprints(districts: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """OSM building footprints covering the districts, from the cached Geofabrik extract."""
    extract = sources.download(sources.OSM_EXTRACT_URL, sources.OSM_EXTRACT_FILE)
    buildings = gpd.read_file(
        extract,
        layer=BUILDING_LAYER,
        bbox=tuple(districts.total_bounds),
        where=BUILDING_FILTER,
        columns=["osm_id", "osm_way_id", "building", "other_tags"],
    )
    footprints = to_footprints(buildings)
    log.info("read %d OSM building footprints", len(footprints))
    return footprints[FOOTPRINT_COLUMNS]
