import zipfile

import pandas as pd
import pytest

from sitetwin.config import STORAGE_SRID
from sitetwin.etl.facilities import load_facilities
from sitetwin.etl.transit import read_stops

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


MESSY_STOPS_TXT = """stop_id,stop_name,stop_lat,stop_lon,location_type
0042,A,42.69,23.32,0
0043,B,42.70,23.33,
0043,B dup,42.70,23.33,0
0044,Central station,42.71,23.30,1
0045,Bad coords,abc,23.30,0
0046,Suburb,43.50,23.30,0
"""


@pytest.fixture
def messy_feed(tmp_path):
    path = tmp_path / "messy.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("stops.txt", MESSY_STOPS_TXT)
    return path


def test_only_valid_boardable_unique_stops_inside_sofia_are_kept(messy_feed):
    assert read_stops(messy_feed)["name"].tolist() == ["A", "B"]


def test_stop_ids_keep_leading_zeros(messy_feed):
    assert read_stops(messy_feed)["source_ref"].iloc[0] == "0042"


def test_loading_an_empty_set_is_refused_before_touching_the_database():
    empty = pd.DataFrame(columns=["category", "name", "address", "source_ref", "lat", "lon"])
    with pytest.raises(RuntimeError):
        load_facilities(None, empty, "dataset", "url", "licence")
