"""ETL steps for the ``facilities`` table: OSM pharmacies and GTFS transit stops.

The transform functions are pure (DataFrame in, DataFrame out) so they can be tested
without a database or network. Only ``fetch_*``, ``load_facilities`` and ``run_*`` do I/O.
"""

import logging
import zipfile
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import box
from sqlalchemy import Engine, text

from sitetwin.config import SOFIA_BOUNDS
from sitetwin.etl import db, sources

log = logging.getLogger(__name__)

PHARMACY = "pharmacy"
STOP = "transit_stop"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
WGS84 = "EPSG:4326"
UTM35N = "EPSG:32635"
OSM_PHARMACY_TAGS = {"amenity": "pharmacy"}
GTFS_STOPS_MEMBER = "stops.txt"
BOARDABLE_LOCATION_TYPES = {0}
FACILITY_COLUMNS = ["category", "name", "address", "source_ref", "lat", "lon"]

UPSERT = text(
    """
    INSERT INTO facilities (dataset_id, source_ref, category, name, address, geom)
    VALUES (:dataset_id, :source_ref, :category, :name, :address,
            ST_SetSRID(ST_MakePoint(:lon, :lat), 4326))
    ON CONFLICT (dataset_id, source_ref) DO UPDATE
    SET category = EXCLUDED.category,
        name = EXCLUDED.name,
        address = EXCLUDED.address,
        geom = EXCLUDED.geom
    """
)
DELETE_STALE = text(
    """
    DELETE FROM facilities
    WHERE dataset_id = :dataset_id AND NOT (source_ref = ANY(:refs))
    """
)


def _empty() -> pd.DataFrame:
    return pd.DataFrame(columns=FACILITY_COLUMNS)


def _column(frame: pd.DataFrame, name: str) -> pd.Series:
    """``frame[name]``, or an all-missing column when the source lacks it."""
    if name in frame:
        return frame[name]
    return pd.Series(pd.NA, index=frame.index, dtype="object")


def _inside_sofia(lat: pd.Series, lon: pd.Series) -> pd.Series:
    lon_min, lat_min, lon_max, lat_max = SOFIA_BOUNDS
    return lat.between(lat_min, lat_max) & lon.between(lon_min, lon_max)


def _representative_points(geometry: gpd.GeoSeries) -> gpd.GeoSeries:
    """Points stay as they are; polygons become centroids (computed in metres)."""
    return geometry.to_crs(UTM35N).centroid.to_crs(WGS84)


def pharmacies_from_osm(features: gpd.GeoDataFrame) -> pd.DataFrame:
    """Normalise ``amenity=pharmacy`` features (as returned by OSMnx) to facility rows."""
    if features.empty:
        return _empty()
    element = features.index.get_level_values(0).astype(str)
    osm_id = features.index.get_level_values(1).astype(str)
    features = features.reset_index(drop=True)
    points = _representative_points(features.geometry)

    street = _column(features, "addr:street").fillna("").astype(str)
    number = _column(features, "addr:housenumber").fillna("").astype(str)
    address = (street + " " + number).str.strip()

    frame = pd.DataFrame(
        {
            "category": PHARMACY,
            "name": _column(features, "name"),
            "address": address.where(address != ""),
            "source_ref": element + "/" + osm_id,
            "lat": points.y,
            "lon": points.x,
        }
    )
    return _clean(frame, what="OSM pharmacies")


def stops_from_gtfs(stops: pd.DataFrame) -> pd.DataFrame:
    """Normalise a GTFS ``stops.txt`` table (read with ``dtype=str``) to facility rows."""
    if stops.empty:
        return _empty()
    if "location_type" in stops:
        kind = pd.to_numeric(stops["location_type"], errors="coerce").fillna(0)
        stops = stops[kind.isin(BOARDABLE_LOCATION_TYPES)]
    stops = stops.reset_index(drop=True)

    frame = pd.DataFrame(
        {
            "category": STOP,
            "name": _column(stops, "stop_name"),
            "address": pd.NA,
            "source_ref": stops["stop_id"].astype(str),
            "lat": pd.to_numeric(stops["stop_lat"], errors="coerce"),
            "lon": pd.to_numeric(stops["stop_lon"], errors="coerce"),
        }
    )
    return _clean(frame, what="GTFS stops")


def _clean(frame: pd.DataFrame, what: str) -> pd.DataFrame:
    """Drop rows with unusable coordinates (or outside Sofia) and duplicate source ids."""
    total = len(frame)
    frame = frame[_inside_sofia(frame["lat"], frame["lon"])]
    frame = frame.drop_duplicates("source_ref")
    if len(frame) < total:
        log.warning(
            "%s: dropped %d of %d rows (bad coordinates, outside Sofia, duplicates)",
            what,
            total - len(frame),
            total,
        )
    return frame.reset_index(drop=True)[FACILITY_COLUMNS]


def read_gtfs_stops(path: Path) -> pd.DataFrame:
    """Read ``stops.txt`` from a GTFS zip as strings (keeps ids like ``0042`` intact)."""
    with zipfile.ZipFile(path) as archive, archive.open(GTFS_STOPS_MEMBER) as member:
        return pd.read_csv(member, dtype=str, encoding="utf-8-sig")


def fetch_osm_pharmacies() -> gpd.GeoDataFrame:
    """Download all pharmacies inside Sofia's bounding box from OpenStreetMap."""
    import osmnx as ox 

    lon_min, lat_min, lon_max, lat_max = SOFIA_BOUNDS
    return ox.features_from_polygon(box(lon_min, lat_min, lon_max, lat_max), OSM_PHARMACY_TAGS)


def load_facilities(
    engine: Engine, frame: pd.DataFrame, dataset: str, source_url: str, license_: str
) -> int:
    """Upsert ``frame`` into ``facilities`` under ``dataset`` and drop rows that vanished.

    Rows are matched on (dataset_id, source_ref), so re-running is safe and ids stay stable.
    The dataset is registered through ``db.register_dataset`` in the same transaction.
    """
    if frame.empty:
        raise RuntimeError(f"refusing to replace dataset '{dataset}' with an empty set")
    records = frame.astype(object).where(frame.notna(), None).to_dict("records")
    with engine.begin() as conn:
        dataset_id = db.register_dataset(conn, dataset, source_url, license_)
        conn.execute(UPSERT, [{**record, "dataset_id": dataset_id} for record in records])
        conn.execute(DELETE_STALE, {"dataset_id": dataset_id, "refs": list(frame["source_ref"])})
    return len(records)


def run_pharmacies(engine: Engine) -> None:
    """ETL step: OSM pharmacies -> ``facilities`` (category ``pharmacy``)."""
    frame = pharmacies_from_osm(fetch_osm_pharmacies())
    count = load_facilities(
        engine, frame, sources.OSM_PHARMACIES_DATASET, OVERPASS_URL, sources.OSM_LICENSE
    )
    log.info("stored %d pharmacies", count)


def run_stops(engine: Engine, refresh: bool = True) -> None:
    """ETL step: GTFS stops -> ``facilities`` (category ``transit_stop``).

    ``sources.download`` caches forever, so the cached zip is dropped first when
    ``refresh`` is set; the timetable changes, unlike the one-off cadastre files.
    """
    if refresh:
        (sources.data_dir() / sources.GTFS_FILE).unlink(missing_ok=True)
    path = sources.download(sources.GTFS_URL, sources.GTFS_FILE)
    frame = stops_from_gtfs(read_gtfs_stops(path))
    count = load_facilities(
        engine, frame, sources.GTFS_DATASET, sources.GTFS_URL, sources.GTFS_LICENSE
    )
    log.info("stored %d transit stops", count)