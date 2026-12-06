import geopandas as gpd
import pandas as pd
from shapely.geometry import Point, Polygon, box

from sitetwin.etl.buildings import classify_osm_use, classify_use, fill_floors, osm_only


def test_known_functions_map_to_use_types():
    functions = pd.Series(
        [
            "Жилищна сграда - многофамилна",
            "Жилищна сграда със смесено предназначение",
            "Сграда за търговия",
        ]
    )
    assert classify_use(functions).tolist() == ["residential", "mixed", "commercial"]


def test_unlisted_function_is_other():
    assert classify_use(pd.Series(["Хангар, депо, гараж", "нещо ново"])).tolist() == [
        "other",
        "other",
    ]


def test_missing_floors_take_median_of_same_use_type_in_district():
    floors = pd.Series([4, 6, 0, 10])
    district = pd.Series([1, 1, 1, 2])
    use = pd.Series(["residential"] * 4)
    assert fill_floors(floors, district, use).tolist() == [4, 6, 5, 10]


def test_floors_of_other_use_types_do_not_influence_the_median():
    floors = pd.Series([8, 0, 1])
    district = pd.Series([1, 1, 1])
    use = pd.Series(["residential", "residential", "other"])
    assert fill_floors(floors, district, use).tolist() == [8, 8, 1]


def test_district_without_known_floors_falls_back_to_city_median_of_use_type():
    floors = pd.Series([4, 0])
    district = pd.Series([1, 2])
    use = pd.Series(["residential", "residential"])
    assert fill_floors(floors, district, use).tolist() == [4, 4]


def test_use_type_without_any_floors_gets_one_floor():
    assert fill_floors(pd.Series([0]), pd.Series([1]), pd.Series(["other"])).tolist() == [1]


def test_osm_tags_map_to_use_types():
    tags = pd.Series(["apartments", "retail", "garage", "yes", "yes"])
    area = pd.Series([400.0, 200.0, 30.0, 120.0, 20.0])
    assert classify_osm_use(tags, area).tolist() == [
        "residential",
        "commercial",
        "other",
        "residential",
        "other",
    ]


def footprint(lon: float, lat: float, side: float = 0.0002) -> Polygon:
    return box(lon, lat, lon + side, lat + side)


def test_osm_building_near_a_cadastre_building_is_not_added_again():
    footprints = gpd.GeoDataFrame(
        {
            "source_ref": ["way/1", "way/2"],
            "building": ["apartments", "apartments"],
            "levels": [5.0, None],
            "address": [None, None],
            "area_m2": [300.0, 300.0],
        },
        geometry=[footprint(23.30, 42.68), footprint(23.35, 42.68)],
        crs=4326,
    )
    cadastre = gpd.GeoDataFrame(geometry=[Point(23.3001, 42.6801)], crs=4326)
    assert osm_only(footprints, cadastre)["source_ref"].tolist() == ["way/2"]
