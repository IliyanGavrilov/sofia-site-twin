import numpy as np
from builders import city

from sitetwin.domain import Weights
from sitetwin.model.recommend import recommend, spaced_top


def test_spaced_top_skips_sites_too_close_to_a_pick():
    xy = np.array([[0, 0], [100, 0], [600, 0], [1200, 0]], float)
    assert spaced_top(xy, np.arange(4), count=3, spacing_m=500) == [0, 2, 3]


def test_spaced_top_stops_at_count():
    xy = np.array([[0, 0], [600, 0], [1200, 0]], float)
    assert spaced_top(xy, np.arange(3), count=2, spacing_m=500) == [0, 1]


def test_only_cells_with_commercial_premises_are_recommended():
    model = city([0, 1000, 2000], [900, 10, 10], [3000], commercial=[False, True, True])
    picks = recommend(model, 500, Weights(), count=5).top
    assert "cell-0" not in [p.h3_index for p in picks]


def test_recommendations_are_ranked_by_index():
    model = city([0, 700, 1400, 2100], [400, 300, 200, 100], [5000])
    picks = recommend(model, 500, Weights(), count=4).top
    indices = [p.score.index for p in picks]
    assert indices == sorted(indices, reverse=True)


def test_recommendation_reports_newly_served_residents():
    model = city([0, 200, 3000], [100, 40, 70], [3100])
    best = recommend(model, 500, Weights(), count=1).top[0]
    assert best.score.newly_served == 140


def test_heatmap_covers_every_cell():
    model = city([0, 700, 1400], [10, 20, 30], [5000], commercial=[True, False, False])
    assert len(recommend(model, 500, Weights()).heatmap) == 3
