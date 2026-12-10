import geopandas as gpd
import pandas as pd
from sqlalchemy import Engine, text

from sitetwin.config import SOFIA_BOUNDS
from sitetwin.etl import db

PHARMACY = "pharmacy"
WGS84 = "EPSG:4326"
UTM35N = "EPSG:32635"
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


def _clean(frame: pd.DataFrame, what: str) -> pd.DataFrame:
    """Drop rows with unusable coordinates (or outside Sofia) and duplicate source ids."""
    frame = frame[_inside_sofia(frame["lat"], frame["lon"])]
    frame = frame.drop_duplicates("source_ref")
    return frame.reset_index(drop=True)[FACILITY_COLUMNS]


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
