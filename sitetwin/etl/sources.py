import logging
import os
import time
from pathlib import Path

import requests

log = logging.getLogger(__name__)

DATA_DIR_ENV = "SITETWIN_DATA_DIR"
DEFAULT_DATA_DIR = "data"
USER_AGENT = "sitetwin-etl/1.0"
CONNECT_TIMEOUT_S = 30
READ_TIMEOUT_S = 300
CHUNK_BYTES = 1 << 20
MAX_ATTEMPTS = 4
HTTP_SERVER_ERROR = 500
BACKOFF_BASE_S = 2.0

SOFIAPLAN_API = "https://api.sofiaplan.bg/datasets"
SOFIAPLAN_LICENSE = "Free use, attribution: Sofiaplan / NAG"
OSM_LICENSE = "ODbL 1.0, (c) OpenStreetMap contributors"

DISTRICTS_URL = f"{SOFIAPLAN_API}/350"
DISTRICTS_FILE = "sofiaplan_districts_350.geojson"
DISTRICTS_DATASET = "sofiaplan_districts"
OSM_DISTRICTS_DATASET = "osm_districts"

BUILDING_ATTRS_URL = f"{SOFIAPLAN_API}/245"
BUILDING_ATTRS_FILE = "sofiaplan_buildings_245.geojson"
BUILDING_ATTRS_DATASET = "sofiaplan_buildings_cadastre_2019"

OSM_EXTRACT_URL = "https://download.geofabrik.de/europe/bulgaria-latest.osm.pbf"
OSM_EXTRACT_FILE = "bulgaria-latest.osm.pbf"
OSM_FOOTPRINTS_DATASET = "osm_building_footprints"

NSI_URL = "https://nsi.bg/sites/default/files/files/pressreleases/Census2021_Population_SOF.pdf"
NSI_LICENSE = "NSI statistical data, free reuse with attribution"
NSI_DATASET = "nsi_census_2021_districts"

GHS_URL = (
    "https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/GHS_POP_GLOBE_R2023A/"
    "GHS_POP_E2025_GLOBE_R2023A_54009_100/V1-0/tiles/"
    "GHS_POP_E2025_GLOBE_R2023A_54009_100_V1_0_R4_C20.zip"
)
GHS_FILE = "ghs_pop_e2025_r4_c20.zip"
GHS_TIF = "GHS_POP_E2025_GLOBE_R2023A_54009_100_V1_0_R4_C20.tif"
GHS_LICENSE = "CC BY 4.0, (c) European Union, GHSL R2023A"
GHS_DATASET = "ghs_pop_2025"

GTFS_URL = "https://gtfs.sofiatraffic.bg/api/v1/static"
GTFS_FILE = "sofia_traffic_gtfs.zip"
GTFS_LICENSE = "Creative Commons Attribution 4.0 International (CC BY 4.0)"
GTFS_DATASET = "sofia_traffic_gtfs_stops"
OSM_PHARMACIES_DATASET = "osm_pharmacies"


def data_dir() -> Path:
    """Local cache directory for downloaded source files."""
    path = Path(os.environ.get(DATA_DIR_ENV, DEFAULT_DATA_DIR))
    path.mkdir(parents=True, exist_ok=True)
    return path


def _is_retryable(error: requests.RequestException) -> bool:
    if isinstance(error, requests.HTTPError):
        return error.response.status_code >= HTTP_SERVER_ERROR
    return isinstance(error, requests.ConnectionError | requests.Timeout)


def _fetch(url: str, target: Path) -> None:
    with requests.get(
        url,
        stream=True,
        headers={"User-Agent": USER_AGENT},
        timeout=(CONNECT_TIMEOUT_S, READ_TIMEOUT_S),
    ) as response:
        response.raise_for_status()
        with target.open("wb") as out:
            for chunk in response.iter_content(CHUNK_BYTES):
                out.write(chunk)


def download(url: str, filename: str) -> Path:
    """Fetch ``url`` into the data directory unless already cached; returns the file path."""
    target = data_dir() / filename
    if target.exists():
        return target
    partial = target.with_name(target.name + ".part")
    attempt = 1
    while True:
        try:
            _fetch(url, partial)
            break
        except requests.RequestException as error:
            if attempt >= MAX_ATTEMPTS or not _is_retryable(error):
                raise
            log.warning("download of %s failed (%s), retrying", url, error)
            time.sleep(BACKOFF_BASE_S**attempt)
            attempt += 1
    partial.replace(target)
    log.info("downloaded %s", target)
    return target
