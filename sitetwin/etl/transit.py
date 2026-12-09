from pathlib import Path

import geopandas as gpd
from sqlalchemy import Engine


def read_stops(gtfs_zip: Path) -> gpd.GeoDataFrame:
    """Stops of a GTFS feed as points in EPSG:4326 with ``source_ref, name``."""
    raise NotImplementedError("GTFS stops are not loaded yet")


def run(engine: Engine) -> None:
    """Replace the ``transit_stop`` rows of ``facilities`` with the stops of the Sofia GTFS feed."""
    raise NotImplementedError("the transit step is not implemented yet")
