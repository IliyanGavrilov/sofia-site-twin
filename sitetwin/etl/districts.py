import logging

import geopandas as gpd
import osmnx as ox
import pandas as pd
import requests
from sqlalchemy import Connection, text

from sitetwin import config
from sitetwin.etl import db, sources
from sitetwin.etl.nsi import nsi_districts

log = logging.getLogger(__name__)

DISTRICT_COLUMNS = ["id", "name", "geometry"]
OSM_DISTRICT_TAGS = {"boundary": "administrative", "admin_level": "6"}
OSM_DISTRICT_PREFIX = "Район "

UPSERT_DISTRICT = text(
    """
    INSERT INTO districts (id, name, geom)
    VALUES (:id, :name, ST_Multi(ST_GeomFromWKB(:wkb, :srid)))
    ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, geom = EXCLUDED.geom
    """
)
SELECT_DISTRICTS = "SELECT id, name, geom AS geometry FROM districts ORDER BY id"


def canonical_names(names: pd.Series) -> pd.DataFrame:
    """Match raw district names to the NSI reference by case-folded name; returns id and name."""
    reference = nsi_districts().assign(key=lambda df: df["district"].str.casefold())
    keys = names.str.casefold().rename("key")
    matched = keys.to_frame().merge(reference, on="key", how="left")
    missing = names[matched["id"].isna().to_numpy()]
    if not missing.empty:
        raise ValueError(f"districts without NSI figures: {sorted(missing)}")
    return matched[["id", "district"]].rename(columns={"district": "name"}).set_index(names.index)


def from_sofiaplan() -> gpd.GeoDataFrame:
    """Official district polygons from the Sofiaplan open-data API."""
    raw = gpd.read_file(sources.download(sources.DISTRICTS_URL, sources.DISTRICTS_FILE))
    named = canonical_names(raw["obns_cyr"])
    return gpd.GeoDataFrame(
        {"id": raw["obns_num"].astype(int), "name": named["name"]},
        geometry=raw.geometry,
        crs=raw.crs,
    )


def from_osm() -> gpd.GeoDataFrame:
    """District polygons from OSM admin_level=6 relations named "Район ..."."""
    west, south, east, north = config.SOFIA_BOUNDS
    features = ox.features_from_bbox((west, south, east, north), OSM_DISTRICT_TAGS)
    features = features[features["name"].str.startswith(OSM_DISTRICT_PREFIX, na=False)]
    polygons = features[features.geom_type.isin(["Polygon", "MultiPolygon"])]
    names = polygons["name"].str.removeprefix(OSM_DISTRICT_PREFIX)
    named = canonical_names(names)
    return gpd.GeoDataFrame(
        {"id": named["id"], "name": named["name"]}, geometry=polygons.geometry, crs=polygons.crs
    )


def load_districts() -> tuple[gpd.GeoDataFrame, str]:
    """District polygons and the name of the dataset they came from; OSM only as a fallback."""
    try:
        return from_sofiaplan(), sources.DISTRICTS_DATASET
    except (requests.RequestException, ValueError, OSError) as error:
        log.warning("Sofiaplan districts unavailable (%s), falling back to OSM", error)
        return from_osm(), sources.OSM_DISTRICTS_DATASET


def store_districts(conn: Connection) -> int:
    """Fetch the 24 districts and upsert them; returns the row count."""
    districts, dataset = load_districts()
    if dataset == sources.DISTRICTS_DATASET:
        db.register_dataset(conn, dataset, sources.DISTRICTS_URL, sources.SOFIAPLAN_LICENSE)
    else:
        db.register_dataset(conn, dataset, "https://www.openstreetmap.org", sources.OSM_LICENSE)
    db.register_dataset(conn, sources.NSI_DATASET, sources.NSI_URL, sources.NSI_LICENSE)
    projected = districts.to_crs(config.STORAGE_SRID)
    rows = [
        {"id": int(row.id), "name": row.name, "wkb": row.geometry.wkb, "srid": config.STORAGE_SRID}
        for row in projected.itertuples()
    ]
    conn.execute(UPSERT_DISTRICT, rows)
    return len(rows)


def read_districts(conn: Connection) -> gpd.GeoDataFrame:
    """Districts stored in the database as id, name, geometry."""
    return gpd.read_postgis(text(SELECT_DISTRICTS), conn, geom_col="geometry")
