
import logging
import zipfile
from pathlib import Path

import geopandas as gpd
import pandas as pd
from sqlalchemy import Engine

from sitetwin.config import SOFIA_BOUNDS, STORAGE_SRID
from sitetwin.etl import facilities, sources

log = logging.getLogger(__name__)

GTFS_STOPS_MEMBER = "stops.txt"
WGS84 = "EPSG:4326"
BOARDABLE_LOCATION_TYPES = {0}
STOP = "transit_stop"

def read_stops(gtfs_zip: Path) -> gpd.GeoDataFrame:
    """Read boardable GTFS stops as points in the configured storage CRS."""
    with zipfile.ZipFile(gtfs_zip) as archive:
        with archive.open(GTFS_STOPS_MEMBER) as member:
            stops = pd.read_csv(member, dtype=str, encoding="utf-8-sig")

    if stops.empty:
        return gpd.GeoDataFrame(
            {
                "source_ref": pd.Series(dtype="object"),
                "name": pd.Series(dtype="object"),
            },
            geometry=gpd.GeoSeries([], crs=WGS84),
            crs=WGS84,
        ).to_crs(epsg=STORAGE_SRID)

    if "location_type" in stops:
        location_type = (
            pd.to_numeric(stops["location_type"], errors="coerce")
            .fillna(0)
        )
        stops = stops[location_type.isin(BOARDABLE_LOCATION_TYPES)].copy()

    stops["stop_lat"] = pd.to_numeric(stops["stop_lat"], errors="coerce")
    stops["stop_lon"] = pd.to_numeric(stops["stop_lon"], errors="coerce")

    lon_min, lat_min, lon_max, lat_max = SOFIA_BOUNDS

    valid = (
        stops["stop_lat"].between(lat_min, lat_max)
        & stops["stop_lon"].between(lon_min, lon_max)
        & stops["stop_id"].notna()
    )
    stops = stops.loc[valid].drop_duplicates("stop_id").copy()

    result = gpd.GeoDataFrame(
        {
            "source_ref": stops["stop_id"].astype(str),
            "name": stops["stop_name"],
        },
        geometry=gpd.points_from_xy(stops["stop_lon"], stops["stop_lat"]),
        crs=WGS84,
    )

    return result.reset_index(drop=True).to_crs(epsg=STORAGE_SRID)


def run(engine: Engine) -> None:
    (sources.data_dir() / sources.GTFS_FILE).unlink(missing_ok=True)

    path = sources.download(sources.GTFS_URL, sources.GTFS_FILE)
    stops = read_stops(path)

    geographic = stops.to_crs(WGS84)

    frame = pd.DataFrame(
        {
            "category": STOP,
            "name": geographic["name"],
            "address": None,
            "source_ref": geographic["source_ref"],
            "lat": geographic.geometry.y,
            "lon": geographic.geometry.x,
        }
    )

    count = facilities.load_facilities(
        engine,
        frame,
        sources.GTFS_DATASET,
        sources.GTFS_URL,
        sources.GTFS_LICENSE,
    )

    log.info("stored %d transit stops", count)
