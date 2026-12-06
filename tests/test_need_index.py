import numpy as np
import pytest
from builders import city, north_of_centre

from sitetwin.domain import Location, Weights
from sitetwin.model.need_index import percentile_rank

ONLY_UNSERVED = Weights(unserved=1, distance=0, market_share=0, transit=0, commercial=0)


def test_percentile_rank_spans_zero_to_one():
    reference = np.array([0.0, 0.0, 5.0, 10.0])
    assert percentile_rank(reference, reference).tolist() == [0, 0, 2 / 3, 1]


def test_unserved_counts_only_residents_without_a_pharmacy_in_radius():
    model = city([0, 200, 1500], [100, 40, 70], pharmacy_offsets_m=[1600])
    assert model.baseline(500)["unserved"].tolist() == [140, 140, 0]


def test_without_pharmacies_every_resident_in_radius_is_unserved():
    model = city([0, 200, 1500], [100, 40, 70], pharmacy_offsets_m=[])
    assert model.baseline(500)["unserved"].tolist() == [140, 140, 70]


def test_index_is_the_sum_of_contributions():
    scored = city([0, 400, 900], [10, 20, 30], [1200]).score_cells(500, Weights())
    points = scored.filter(like="_points").sum(axis=1)
    assert np.allclose(scored["index"], points)


def test_index_stays_within_bounds_for_unnormalised_weights():
    weights = Weights(unserved=1, distance=1, market_share=1, transit=1, commercial=1)
    scored = city([0, 400, 900], [10, 20, 30], [1200]).score_cells(500, weights)
    assert scored["index"].between(0, 100).all()


def test_most_unserved_cell_scores_highest_on_unserved_alone():
    scored = city([0, 300, 2000], [500, 10, 10], [2100]).score_cells(500, ONLY_UNSERVED)
    assert scored["index"].idxmax() == 0


def test_point_at_a_cell_centre_matches_that_cells_index():
    model = city([0, 400, 900], [10, 20, 30], [1200])
    expected = model.score_cells(500, Weights())["index"][1]
    score = model.score_location(Location(*north_of_centre(400)), 500, Weights())
    assert np.isclose(score.index, expected)


def test_disallowed_radius_is_rejected():
    with pytest.raises(ValueError):
        city([0], [10], [100]).score_cells(450, Weights())
