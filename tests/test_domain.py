import pytest

from sitetwin.domain import Location, Scenario, Weights


def test_weights_are_rescaled_to_sum_to_one():
    shares = Weights(unserved=1, distance=1, market_share=0, transit=0, commercial=0).normalised()
    assert shares["unserved"] == shares["distance"] == 0.5


@pytest.mark.parametrize("value", [-0.1, 1.1])
def test_weight_outside_unit_interval_is_rejected(value):
    with pytest.raises(ValueError):
        Weights(unserved=value)


def test_all_zero_weights_are_rejected():
    with pytest.raises(ValueError):
        Weights(unserved=0, distance=0, market_share=0, transit=0, commercial=0)


def test_location_outside_sofia_is_rejected():
    with pytest.raises(ValueError):
        Location(lat=42.15, lon=24.75)


def test_scenario_rejects_radius_outside_the_allowed_set():
    with pytest.raises(ValueError):
        Scenario(radius_m=450)
