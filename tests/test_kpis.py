import numpy as np
import pytest
from builders import city

from sitetwin.model.kpis import network_kpis

pytestmark = pytest.mark.xfail(raises=NotImplementedError, strict=True, reason="not built yet")


def test_residents_beyond_the_radius_are_unserved():
    model = city([0, 300, 1500], [100, 40, 70], pharmacy_offsets_m=[0])
    assert network_kpis(model, model.pharmacy_xy, 500).unserved_residents == 70


def test_mean_distance_is_weighted_by_residents():
    model = city([0, 400], [300, 100], pharmacy_offsets_m=[0])
    assert np.isclose(network_kpis(model, model.pharmacy_xy, 500).mean_distance_m, 100, rtol=1e-2)


def test_residents_per_pharmacy_counts_added_sites():
    model = city([0, 1000], [300, 100], pharmacy_offsets_m=[0])
    added = model.cell_xy[[1]]
    assert network_kpis(model, model.pharmacy_xy, 500, added).residents_per_pharmacy == 200


def test_market_share_is_absent_without_added_sites():
    model = city([0, 1000], [300, 100], pharmacy_offsets_m=[0])
    assert network_kpis(model, model.pharmacy_xy, 500).new_market_share_pct is None


def test_added_site_without_competitors_takes_the_whole_market():
    model = city([0, 300], [300, 100], pharmacy_offsets_m=[])
    kpis = network_kpis(model, model.pharmacy_xy, 500, model.cell_xy[[0]])
    assert kpis.new_market_share_pct == 100
