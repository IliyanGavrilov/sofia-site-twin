import pandas as pd
import pytest
from builders import city

from sitetwin.model.districts import district_summary


def two_districts(residents: list[float], pharmacy_offsets_m: list[float]):
    model = city([0, 300, 3000], residents, pharmacy_offsets_m)
    model.cells["district_id"] = [1, 1, 2]
    return model


def scored(index: list[float]) -> pd.DataFrame:
    return pd.DataFrame({"index": index})


def test_need_index_is_weighted_by_residents():
    model = two_districts([300, 100, 50], [])
    summary = district_summary(model, scored([80, 0, 10]))
    assert summary.loc[1, "need_index"] == pytest.approx(60)


def test_district_without_residents_takes_the_plain_mean():
    model = two_districts([0, 0, 50], [])
    summary = district_summary(model, scored([80, 20, 10]))
    assert summary.loc[1, "need_index"] == pytest.approx(50)


def test_pharmacies_count_in_the_district_of_their_nearest_cell():
    model = two_districts([10, 10, 10], [20, 280, 2900])
    assert district_summary(model, scored([0, 0, 0]))["pharmacies"].to_dict() == {1: 2, 2: 1}


def test_districts_without_pharmacies_count_zero():
    model = two_districts([10, 10, 10], [])
    assert district_summary(model, scored([0, 0, 0]))["pharmacies"].tolist() == [0, 0]
