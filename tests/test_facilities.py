import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Point, Polygon

from sitetwin.etl.facilities import (
    PHARMACY,
    STOP,
    load_facilities,
    pharmacies_from_osm,
    stops_from_gtfs,
)


def osm_features() -> gpd.GeoDataFrame:
    index = pd.MultiIndex.from_tuples([("node", 1), ("way", 2), ("node", 3), ("node", 4)])
    square = Polygon([(23.30, 42.70), (23.302, 42.70), (23.302, 42.702), (23.30, 42.702)])
    return gpd.GeoDataFrame(
        {
            "name": ["Apteka A", None, "Far away", "No address"],
            "addr:street": ["Vitosha", None, None, None],
            "addr:housenumber": ["12", None, None, None],
        },
        geometry=[Point(23.32, 42.69), square, Point(10.0, 50.0), Point(23.33, 42.68)],
        index=index,
        crs="EPSG:4326",
    )


def test_pharmacies_get_stable_source_refs_and_addresses():
    frame = pharmacies_from_osm(osm_features())
    assert list(frame.source_ref) == ["node/1", "way/2", "node/4"]
    assert set(frame.category) == {PHARMACY}
    assert frame.loc[0, "address"] == "Vitosha 12"
    assert pd.isna(frame.loc[2, "address"])


def test_pharmacy_outside_sofia_is_dropped():
    assert "node/3" not in set(pharmacies_from_osm(osm_features()).source_ref)


def test_polygon_pharmacy_becomes_its_centroid():
    row = pharmacies_from_osm(osm_features()).set_index("source_ref").loc["way/2"]
    assert row.lon == pytest.approx(23.301, abs=1e-4)
    assert row.lat == pytest.approx(42.701, abs=1e-4)


def test_missing_optional_osm_columns_are_tolerated():
    features = gpd.GeoDataFrame(
        geometry=[Point(23.32, 42.69)],
        index=pd.MultiIndex.from_tuples([("node", 9)]),
        crs="EPSG:4326",
    )
    frame = pharmacies_from_osm(features)
    assert len(frame) == 1 and pd.isna(frame.loc[0, "name"])


def test_empty_osm_result_gives_empty_frame():
    assert pharmacies_from_osm(gpd.GeoDataFrame(geometry=[], crs="EPSG:4326")).empty


def gtfs_stops() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "stop_id": ["0042", "0043", "0043", "0044", "0045", "0046", "0047"],
            "stop_name": ["A", "B", "B dup", "Central station", "Bad coords", "Suburb", "C"],
            "stop_lat": ["42.69", "42.70", "42.70", "42.71", "abc", "43.50", "42.68"],
            "stop_lon": ["23.32", "23.33", "23.33", "23.30", "23.30", "23.30", ""],
            "location_type": ["0", None, "0", "1", "0", "0", "0"],
        }
    )


def test_only_valid_boardable_unique_stops_inside_sofia_are_kept():
    frame = stops_from_gtfs(gtfs_stops())
    assert list(frame.source_ref) == ["0042", "0043"]
    assert set(frame.category) == {STOP}
    assert frame.loc[1, "name"] == "B" 


def test_gtfs_ids_keep_leading_zeros():
    assert stops_from_gtfs(gtfs_stops()).source_ref.iloc[0] == "0042"


def test_loading_an_empty_set_is_refused_before_touching_the_database():
    empty = stops_from_gtfs(gtfs_stops().iloc[0:0])
    with pytest.raises(RuntimeError):
        load_facilities(None, empty, "d", "u", "l")
