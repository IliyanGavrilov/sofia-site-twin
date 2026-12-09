import zipfile

import pytest

from sitetwin.config import STORAGE_SRID
from sitetwin.etl.transit import read_stops

pytestmark = pytest.mark.xfail(raises=NotImplementedError, strict=True, reason="not built yet")

STOPS_TXT = """stop_id,stop_name,stop_lat,stop_lon
A1,Сердика,42.6977,23.3219
B2,НДК,42.6847,23.3189
"""


@pytest.fixture
def feed(tmp_path):
    path = tmp_path / "gtfs.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("stops.txt", STOPS_TXT)
    return path


def test_stops_have_the_facility_columns(feed):
    assert list(read_stops(feed).columns) == ["source_ref", "name", "geometry"]


def test_stops_are_points_in_storage_crs(feed):
    stops = read_stops(feed)
    assert stops.crs.to_epsg() == STORAGE_SRID
    assert (stops.geom_type == "Point").all()


def test_stop_id_becomes_the_source_ref(feed):
    assert read_stops(feed)["source_ref"].tolist() == ["A1", "B2"]
