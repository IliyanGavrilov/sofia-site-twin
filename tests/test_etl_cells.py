import geopandas as gpd
import h3
import pandas as pd
import pytest
from shapely import box

from sitetwin.config import H3_RESOLUTION, SOFIA_CENTRE, STORAGE_SRID
from sitetwin.etl.cells import aggregate_cells, build_cells, cell_polygon, h3_indices

LAT, LON = SOFIA_CENTRE


def test_h3_indices_take_longitude_first():
    cell = h3_indices([LON], [LAT])[0]
    assert cell == h3.latlng_to_cell(LAT, LON, H3_RESOLUTION)


def test_cell_polygon_is_in_lon_lat_order():
    polygon = cell_polygon(h3.latlng_to_cell(LAT, LON, H3_RESOLUTION))
    assert polygon.contains(polygon.centroid)
    assert polygon.bounds[0] == pytest.approx(LON, abs=0.01)


def buildings(rows: list[tuple[str, float, str]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["h3_index", "residents_est", "use_type"])


NO_FALLBACK = pd.DataFrame({"h3_index": [], "residents": []})


def test_cell_residents_sum_its_buildings():
    cells = aggregate_cells(buildings([("a", 10, "residential"), ("a", 5, "mixed")]), NO_FALLBACK)
    assert cells.loc["a", "residents"] == 15


def test_mixed_or_commercial_building_makes_cell_commercial():
    cells = aggregate_cells(
        buildings([("a", 10, "residential"), ("b", 0, "commercial"), ("c", 4, "mixed")]),
        NO_FALLBACK,
    )
    assert cells["has_commercial"].to_dict() == {"a": False, "b": True, "c": True}


def test_cell_with_neither_residents_nor_commercial_use_is_dropped():
    cells = aggregate_cells(buildings([("a", 0, "other"), ("b", 3, "residential")]), NO_FALLBACK)
    assert cells.index.tolist() == ["b"]


def test_fallback_cells_are_added_with_their_residents():
    fallback = pd.DataFrame({"h3_index": ["z", "a"], "residents": [7.0, 2.0]})
    cells = aggregate_cells(buildings([("a", 10, "residential")]), fallback)
    assert cells["residents"].to_dict() == {"a": 12.0, "z": 7.0}
    assert not cells.loc["z", "has_commercial"]


def test_cell_centre_outside_every_district_takes_the_nearest_one():
    inside = h3.latlng_to_cell(LAT, LON, H3_RESOLUTION)
    outside = h3.latlng_to_cell(LAT - 0.055, LON, H3_RESOLUTION)
    districts = gpd.GeoDataFrame(
        {"id": [1, 2]},
        geometry=[
            box(LON - 0.01, LAT - 0.01, LON + 0.01, LAT + 0.01),
            box(LON - 0.01, LAT - 0.05, LON + 0.01, LAT - 0.03),
        ],
        crs=STORAGE_SRID,
    )
    cells = pd.DataFrame({"residents": [1.0, 1.0]}, index=[inside, outside])
    result = build_cells(cells, districts).set_index("h3_index")
    assert result["district_id"].to_dict() == {inside: 1, outside: 2}
