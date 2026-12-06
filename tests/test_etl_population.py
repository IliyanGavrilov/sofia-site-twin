import pandas as pd
import pytest

from sitetwin.etl.population import (
    allocate_residents,
    ghs_correlation,
    residential_area,
)


def buildings(rows: list[tuple[int, str, str, int, float]]) -> pd.DataFrame:
    return pd.DataFrame(
        rows, columns=["district_id", "h3_index", "use_type", "floors", "footprint_m2"]
    )


def ghs(rows: list[tuple[str, int, float]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["h3_index", "district_id", "ghs_pop"])


def test_residential_area_counts_all_floors_of_residential_buildings():
    area = residential_area(pd.Series(["residential"]), pd.Series([5]), pd.Series([100.0]))
    assert area.tolist() == [500.0]


def test_residential_area_excludes_ground_floor_of_mixed_buildings():
    area = residential_area(pd.Series(["mixed"]), pd.Series([5]), pd.Series([100.0]))
    assert area.tolist() == [400.0]


def test_residential_area_ignores_commercial_and_other_buildings():
    use = pd.Series(["commercial", "other"])
    assert residential_area(use, pd.Series([3, 3]), pd.Series([50.0, 50.0])).tolist() == [0, 0]


def test_district_residents_are_split_by_residential_area_and_match_the_total():
    frame = buildings([(1, "a", "residential", 1, 100.0), (1, "b", "residential", 3, 100.0)])
    allocation = allocate_residents(frame, ghs([]), pd.Series({1: 1000}))
    assert allocation.buildings.tolist() == [250.0, 750.0]


def test_each_district_is_scaled_to_its_own_total():
    frame = buildings([(1, "a", "residential", 1, 100.0), (2, "b", "residential", 1, 100.0)])
    allocation = allocate_residents(frame, ghs([]), pd.Series({1: 300, 2: 700}))
    assert allocation.buildings.tolist() == [300.0, 700.0]


def test_cell_without_residential_building_gets_ghs_share_of_the_district_total():
    frame = buildings([(1, "a", "residential", 1, 100.0), (1, "b", "commercial", 2, 100.0)])
    cells = ghs([("a", 1, 30.0), ("b", 1, 10.0)])
    allocation = allocate_residents(frame, cells, pd.Series({1: 1000}))
    assert allocation.fallback_cells["h3_index"].tolist() == ["b"]
    assert allocation.fallback_cells["residents"].tolist() == [250.0]
    assert allocation.buildings.tolist() == [750.0, 0.0]


def test_district_without_residential_buildings_is_covered_by_ghs_cells_alone():
    frame = buildings([(1, "a", "other", 1, 100.0)])
    cells = ghs([("x", 1, 1.0), ("y", 1, 3.0)])
    allocation = allocate_residents(frame, cells, pd.Series({1: 400}))
    assert allocation.fallback_cells["residents"].tolist() == [100.0, 300.0]


def test_ghs_cells_with_no_population_are_not_fallback_cells():
    frame = buildings([(1, "a", "residential", 1, 100.0)])
    cells = ghs([("z", 1, 0.0)])
    assert allocate_residents(frame, cells, pd.Series({1: 100})).fallback_cells.empty


def test_correlation_is_one_for_proportional_cell_populations():
    by_cell = pd.Series({"a": 10.0, "b": 20.0, "c": 30.0})
    cells = ghs([("a", 1, 1.0), ("b", 1, 2.0), ("c", 1, 3.0)])
    assert ghs_correlation(by_cell, cells) == pytest.approx(1.0)
