import pytest
from builders import city

from sitetwin.domain import Weights
from sitetwin.model.validation import leave_one_out


def test_removed_pharmacy_site_scores_above_a_served_site():
    model = city([0, 200, 400, 2000], [300, 300, 300, 10], pharmacy_offsets_m=[200, 2000])
    result = leave_one_out(model, 500, Weights()).set_index("id")
    assert result.loc[1, "index"] > result.loc[2, "index"]


def test_one_row_per_pharmacy():
    model = city([0, 700, 1400], [10, 20, 30], pharmacy_offsets_m=[0, 700, 1400])
    assert leave_one_out(model, 500, Weights())["id"].tolist() == [1, 2, 3]


def test_nearest_other_is_distance_to_the_closest_remaining_pharmacy():
    model = city([0, 700, 1400], [10, 20, 30], pharmacy_offsets_m=[0, 300, 1400])
    result = leave_one_out(model, 500, Weights())
    assert result["nearest_other_m"].to_numpy() == pytest.approx([300, 300, 1100], rel=0.01)
