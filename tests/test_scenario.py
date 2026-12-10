import math

import numpy as np
import pandas as pd
import pytest

from sitetwin.api import simulate
from sitetwin.data import TwinData
from sitetwin.domain import Location, Scenario, Weights
from sitetwin.model.need_index import CityModel
from sitetwin.model.scenario import GAINED, LOST, UNCHANGED

LAT0, LON0 = 42.68, 23.30
STEP = 0.004
GRID = 6


def make_model(pharmacies: list[tuple[int, float, float]] | None = None) -> CityModel:
    """A 6x6 grid of cells with 100 residents each; default: one pharmacy in a corner."""
    rows = [
        {
            "h3_index": f"c{r}{c}",
            "district_id": 1,
            "lat": LAT0 + r * STEP,
            "lon": LON0 + c * STEP,
            "residents": 100.0,
            "has_stop_300m": (r + c) % 2 == 0,
            "has_commercial": r % 2 == 0,
        }
        for r in range(GRID)
        for c in range(GRID)
    ]
    if pharmacies is None:
        pharmacies = [(10, LAT0, LON0)]
    shops = pd.DataFrame(
        [{"id": i, "name": f"P{i}", "lat": lat, "lon": lon} for i, lat, lon in pharmacies],
        columns=["id", "name", "lat", "lon"],
    )
    return CityModel(TwinData(cells=pd.DataFrame(rows), pharmacies=shops))


FAR_CORNER = Location(LAT0 + (GRID - 1) * STEP, LON0 + (GRID - 1) * STEP)


def test_empty_scenario_equals_baseline():
    model = make_model()
    result = simulate(Scenario(), model)
    assert result.scenario.unserved_residents == result.baseline.unserved_residents
    assert result.scenario.mean_distance_m == pytest.approx(result.baseline.mean_distance_m)
    assert result.scenario.residents_per_pharmacy == result.baseline.residents_per_pharmacy
    assert (result.cells.status == UNCHANGED).all()
    assert np.allclose(result.cells.index_baseline, result.cells.index_scenario)


def test_baseline_kpis_match_hand_calculation():
    model = make_model()
    baseline = simulate(Scenario(), model).baseline
    assert baseline.residents_per_pharmacy == 36 * 100
    assert 0 < baseline.unserved_residents < 3600
    assert baseline.new_market_share_pct is None


def test_adding_a_pharmacy_in_an_unserved_area_improves_every_kpi():
    model = make_model()
    result = simulate(Scenario(added=[FAR_CORNER]), model)
    base, scen = result.baseline, result.scenario
    assert scen.unserved_residents < base.unserved_residents
    assert scen.mean_distance_m < base.mean_distance_m
    assert scen.residents_per_pharmacy < base.residents_per_pharmacy
    assert 0 < scen.new_market_share_pct <= 100
    assert GAINED in set(result.cells.status)
    assert LOST not in set(result.cells.status)


def test_removing_the_only_pharmacy_leaves_everyone_unserved():
    model = make_model()
    result = simulate(Scenario(removed=[10]), model)
    assert result.scenario.unserved_residents == 3600
    assert result.scenario.mean_distance_m == math.inf
    assert result.scenario.residents_per_pharmacy == math.inf
    assert LOST in set(result.cells.status)
    assert GAINED not in set(result.cells.status)


def test_removing_a_pharmacy_makes_kpis_worse():
    model = make_model([(10, LAT0, LON0), (11, LAT0 + 5 * STEP, LON0 + 5 * STEP)])
    result = simulate(Scenario(removed=[11]), model)
    assert result.scenario.unserved_residents > result.baseline.unserved_residents
    assert result.scenario.mean_distance_m > result.baseline.mean_distance_m
    assert result.scenario.residents_per_pharmacy > result.baseline.residents_per_pharmacy


def test_adding_and_removing_together():
    model = make_model()
    result = simulate(Scenario(added=[FAR_CORNER], removed=[10]), model)
    assert result.scenario.residents_per_pharmacy == result.baseline.residents_per_pharmacy
    statuses = set(result.cells.status)
    assert GAINED in statuses and LOST in statuses


def test_several_added_pharmacies_report_the_mean_share():
    model = make_model()
    first = Location(LAT0 + 5 * STEP, LON0)
    shares = [
        simulate(Scenario(added=[loc]), model).scenario.new_market_share_pct
        for loc in (first, FAR_CORNER)
    ]
    both = simulate(Scenario(added=[first, FAR_CORNER]), model).scenario.new_market_share_pct
    assert both is not None and 0 < both <= 100
    assert both <= max(shares) + 1e-9


def test_unknown_removed_id_is_rejected():
    with pytest.raises(ValueError, match="unknown pharmacy ids"):
        simulate(Scenario(removed=[999]), make_model())


def test_simulation_does_not_change_the_model_or_the_scenario():
    model = make_model()
    pharmacies = model.pharmacies.copy()
    scenario = Scenario(added=[FAR_CORNER], removed=[10])
    simulate(scenario, model)
    simulate(scenario, model)
    pd.testing.assert_frame_equal(model.pharmacies, pharmacies)
    assert scenario.added == [FAR_CORNER] and scenario.removed == [10]


def test_radius_changes_the_unserved_count():
    model = make_model()
    small = simulate(Scenario(radius_m=300), model).baseline.unserved_residents
    large = simulate(Scenario(radius_m=800), model).baseline.unserved_residents
    assert small > large


def test_weights_change_the_index_but_not_the_kpis():
    model = make_model()
    default = simulate(Scenario(added=[FAR_CORNER]), model)
    skewed = simulate(
        Scenario(
            added=[FAR_CORNER],
            weights=Weights(unserved=1, distance=0, market_share=0, transit=0, commercial=0),
        ),
        model,
    )
    assert default.scenario.unserved_residents == skewed.scenario.unserved_residents
    assert not np.allclose(default.cells.index_scenario, skewed.cells.index_scenario)


def test_cells_table_has_one_row_per_cell_with_the_documented_columns():
    model = make_model()
    cells = simulate(Scenario(added=[FAR_CORNER]), model).cells
    assert len(cells) == GRID * GRID
    assert {
        "h3_index",
        "status",
        "dist_baseline_m",
        "dist_scenario_m",
        "index_baseline",
        "index_scenario",
    } <= set(cells.columns)


def test_a_city_with_no_pharmacies_baseline():
    model = make_model(pharmacies=[])
    base = simulate(Scenario(), model).baseline
    assert base.unserved_residents == 3600
    assert base.mean_distance_m == math.inf
    assert base.residents_per_pharmacy == math.inf


def test_adding_to_a_city_without_pharmacies_wins_the_whole_market():
    result = simulate(Scenario(added=[FAR_CORNER]), make_model(pharmacies=[]))
    assert result.scenario.new_market_share_pct == pytest.approx(100.0)
    assert math.isfinite(result.scenario.mean_distance_m)
    assert result.scenario.residents_per_pharmacy == 3600
