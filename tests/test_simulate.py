import pytest
from builders import city, north_of_centre

from sitetwin.api import simulate
from sitetwin.domain import Location, Scenario

pytestmark = pytest.mark.xfail(raises=NotImplementedError, strict=True, reason="not built yet")

CELLS_M = [0, 300, 2000, 2300]
RESIDENTS = [100, 50, 80, 20]


def test_empty_scenario_matches_the_baseline():
    result = simulate(Scenario(), city(CELLS_M, RESIDENTS, pharmacy_offsets_m=[0]))
    assert result.scenario == result.baseline


def test_pharmacy_in_an_unserved_area_lowers_unserved_residents():
    scenario = Scenario(added=[Location(*north_of_centre(2000))])
    result = simulate(scenario, city(CELLS_M, RESIDENTS, pharmacy_offsets_m=[0]))
    assert result.scenario.unserved_residents < result.baseline.unserved_residents


def test_removing_the_only_pharmacy_leaves_everyone_unserved():
    result = simulate(Scenario(removed=[1]), city(CELLS_M, RESIDENTS, pharmacy_offsets_m=[0]))
    assert result.scenario.unserved_residents == sum(RESIDENTS)


def test_unknown_pharmacy_id_is_rejected():
    with pytest.raises(ValueError):
        simulate(Scenario(removed=[99]), city(CELLS_M, RESIDENTS, pharmacy_offsets_m=[0]))


def test_scenario_has_one_row_per_cell():
    model = city(CELLS_M, RESIDENTS, pharmacy_offsets_m=[0])
    result = simulate(Scenario(added=[Location(*north_of_centre(2000))]), model)
    assert result.cells["h3_index"].tolist() == model.cells["h3_index"].tolist()


def test_scenario_leaves_the_shared_model_untouched():
    model = city(CELLS_M, RESIDENTS, pharmacy_offsets_m=[0])
    before = model.pharmacies.copy()
    simulate(Scenario(added=[Location(*north_of_centre(2000))], removed=[1]), model)
    assert model.pharmacies.equals(before)
