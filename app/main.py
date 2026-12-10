import math
import os
import sys
from pathlib import Path

import pandas as pd
import pydeck as pdk
import requests
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import layers  # noqa: E402
from app.labels import FACTOR_LABELS  # noqa: E402
from app.ogc import fetch_collection  # noqa: E402
from app.recommendations import render_recommendations  # noqa: E402
from sitetwin.api import default_model, recommend, score_location, simulate  # noqa: E402
from sitetwin.config import ALLOWED_RADII_M, DEFAULT_RADIUS_M, DEFAULT_WEIGHTS, SOFIA_CENTRE  # noqa: E402
from sitetwin.domain import Kpis, Location, PointScore, Scenario, ScenarioResult, Weights  # noqa: E402
from sitetwin.export import recommendations_geopackage  # noqa: E402
from sitetwin.model.districts import district_summary  # noqa: E402
from sitetwin.model.need_index import CityModel  # noqa: E402
from sitetwin.model.scenario import network_xy  # noqa: E402

OGC_API_URL_ENV = "OGC_API_URL"
DISTRICTS = "Districts"
CELLS = "Cells"
NO_SHADING = "None"
DETAIL_KEY = "map_detail"
FOCUS_KEY = "map_focus"
SCENARIO_KEY = "map_scenario"
SELECTED_KEY = "map_selected_cell"
MAP_KEY = "site_map"
LEVEL_ZOOM = {DISTRICTS: 9.5, CELLS: 13}
FOCUS_ZOOM = 15
MAP_HEIGHT_PX = 650
ATTRIBUTION = "Map data © OpenStreetMap contributors, basemap © CARTO"
CELL_SHADING = (layers.NEED, layers.SCENARIO_NEED, layers.POPULATION, NO_SHADING)
DISTRICT_SHADING = (layers.NEED, layers.POPULATION, NO_SHADING)
LAYER_TOGGLES = ("Pharmacies", "Recommendations", "District outlines")
SELECTED_PHARMACY_KEY = "map_selected_pharmacy"
TAB_KEY = "main_tabs"
SHADING_KEY = "map_shading"
TAB_KEY = "main_tabs"
SHADING_KEY = "map_shading"
RECOMMENDATION_DETAIL_KEY = "recommendation_map_detail"
RECOMMENDATION_SHADING_KEY = "recommendation_map_shading"
# Smallest change worth showing as a delta; anything below rounds to zero on screen.
DELTA_EPSILON = 0.05

st.set_page_config(page_title="Sofia Site Twin", layout="wide")


@st.cache_data(ttl=3600)
def load_districts(base_url: str) -> dict | None:
    try:
        return fetch_collection(base_url, "districts")
    except (requests.RequestException, ValueError, RuntimeError):
        return None


def focus(lat: float, lon: float) -> None:
    st.session_state[FOCUS_KEY] = (lat, lon)
    st.session_state[DETAIL_KEY] = CELLS


def session_scenario() -> Scenario:
    """The what-if scenario of this browser session; it is never written to the database."""
    return st.session_state.setdefault(SCENARIO_KEY, Scenario())

def handle_tab_change() -> None:
    """Switch map settings when changing between Recommendations and What-if."""
    active_tab = st.session_state[TAB_KEY]

    if active_tab == "What-if scenario":
        st.session_state[RECOMMENDATION_DETAIL_KEY] = st.session_state.get(
            DETAIL_KEY, CELLS
        )
        st.session_state[RECOMMENDATION_SHADING_KEY] = st.session_state.get(
            SHADING_KEY, layers.NEED
        )
        st.session_state[DETAIL_KEY] = CELLS
        st.session_state[SHADING_KEY] = layers.SCENARIO_NEED

    else:
        st.session_state[DETAIL_KEY] = st.session_state.get(
            RECOMMENDATION_DETAIL_KEY, CELLS
        )
        st.session_state[SHADING_KEY] = st.session_state.get(
            RECOMMENDATION_SHADING_KEY, layers.NEED
        )

def clear_selection() -> None:
    st.session_state[SELECTED_KEY] = None
    st.session_state[SELECTED_PHARMACY_KEY] = None


def sidebar_inputs(has_districts: bool,
                   scenario_mode: bool = False,
                   ) -> tuple[int,
                              dict[str, float], str,
                              str, dict[str, bool]]:
    with st.sidebar:
        radius = st.selectbox(
            "Service radius (m)", ALLOWED_RADII_M, index=ALLOWED_RADII_M.index(DEFAULT_RADIUS_M)
        )
        st.subheader("Factor weights")
        weights = {
            factor: st.slider(label, 0.0, 1.0, DEFAULT_WEIGHTS[factor], 0.05, key=f"w_{factor}")
            for factor, label in FACTOR_LABELS.items()
        }
        st.subheader("Layers")

        detail = CELLS
        if has_districts:
            detail = st.radio(
                "Map detail",
                (DISTRICTS, CELLS),
                horizontal=True,
                key=DETAIL_KEY,
                disabled=scenario_mode,
            )

        options = CELL_SHADING if detail == CELLS else DISTRICT_SHADING

        shading = st.radio(
            "Shade the map by",
            options,
            key=SHADING_KEY,
            disabled=scenario_mode,
        )

        shown = {
            name: st.checkbox(name, value=True)
            for name in LAYER_TOGGLES
        }

    return radius, weights, detail, shading, shown



def districts_geojson() -> dict | None:
    if not (url := os.environ.get(OGC_API_URL_ENV)):
        return None
    districts = load_districts(url)
    if districts is None:
        st.warning("District layers are unavailable: the OGC API did not respond.")
    return districts


def map_layers(
    model: CityModel,
    result,
    simulation: ScenarioResult,
    scenario: Scenario,
    detail: str,
    shading: str,
    shown: dict[str, bool],
    districts: dict | None,
) -> list[pdk.Layer]:
    visible = []
    if detail == DISTRICTS and shading != NO_SHADING and districts is not None:
        summary = district_summary(model, result.heatmap)
        visible.append(layers.district_fill_layer(districts, summary, shading))
    elif detail == CELLS and shading == layers.SCENARIO_NEED:
        visible.append(layers.scenario_cell_layer(simulation.cells, shading))
    elif detail == CELLS and shading != NO_SHADING:
        visible.append(layers.cell_layer(result.heatmap, model.cells.residents, shading))
    if shown["District outlines"] and districts is not None:
        visible.append(layers.district_outline_layer(districts))
    if shown["Pharmacies"] and detail == CELLS:
        active_pharmacies = model.pharmacies[
            ~model.pharmacies["id"].isin(scenario.removed)
        ]
        visible.append(layers.pharmacy_layer(active_pharmacies))
    if scenario.added and detail == CELLS:
        visible.append(layers.scenario_pharmacy_layer(scenario.added))
    if shown["Recommendations"]:
        visible.extend(layers.recommendation_layers(result.top))
    return visible


def view_centre(cells: pd.DataFrame, detail: str) -> tuple[float, float]:
    if detail == CELLS:
        return st.session_state.get(FOCUS_KEY, SOFIA_CENTRE)
    return (cells.lat.min() + cells.lat.max()) / 2, (cells.lon.min() + cells.lon.max()) / 2


def selected_objects(event) -> tuple[dict | None, dict | None]:
    """Return the selected H3 cell or existing pharmacy."""
    objects = getattr(getattr(event, "selection", None), "objects", None) or {}

    cells = objects.get("cells", [])
    pharmacies = objects.get("pharmacies", [])

    return (
        cells[0] if cells else None,
        pharmacies[0] if pharmacies else None,
    )


def render_map(
        visible: list[pdk.Layer],
        detail: str,
        centre: tuple[float, float])-> tuple[dict | None, dict | None]:
    focused = detail == CELLS and FOCUS_KEY in st.session_state
    lat, lon = centre
    zoom = FOCUS_ZOOM if focused else LEVEL_ZOOM[detail]
    deck = pdk.Deck(
        layers=visible,
        initial_view_state=pdk.ViewState(latitude=lat, longitude=lon, zoom=zoom),
        tooltip=layers.TOOLTIP,
        map_style=pdk.map_styles.CARTO_LIGHT,
    )
    event = st.pydeck_chart(
        deck,
        height=MAP_HEIGHT_PX,
        key=MAP_KEY,
        on_select="rerun",
        selection_mode="single-object",
    )
    st.caption(ATTRIBUTION)
    return selected_objects(event)


def shown_value(value: float | None, decimals: int, suffix: str = "") -> str:
    if value is None or not math.isfinite(value):
        return "N/A"
    return f"{value:,.{decimals}f}{suffix}"


def shown_delta(
    before: float | None, after: float | None, decimals: int, suffix: str = ""
) -> str | None:
    """Signed change, or ``None`` when there is nothing to compare or it rounds to zero."""
    if before is None or after is None or not math.isfinite(after - before):
        return None
    change = after - before
    if abs(change) < DELTA_EPSILON:
        return None
    return f"{change:+,.{decimals}f}{suffix}"


def render_kpis(baseline: Kpis, scenario: Kpis) -> None:
    """KPI_01-KPI_04 of the scenario, each against the baseline; lower is better for 01-03."""
    st.subheader("City-wide impact")
    metrics = [
        ("Unserved residents", "unserved_residents", 0, ""),
        ("Mean distance", "mean_distance_m", 0, " m"),
        ("Residents per pharmacy", "residents_per_pharmacy", 0, ""),
    ]
    first, second = st.columns(2), st.columns(2)
    for column, (label, field, decimals, suffix) in zip([*first, *second], metrics, strict=False):
        before, after = getattr(baseline, field), getattr(scenario, field)
        column.metric(
            label,
            shown_value(after, decimals, suffix),
            delta=shown_delta(before, after, decimals, suffix),
            delta_color="inverse",
            help=f"Baseline: {shown_value(before, decimals, suffix)}",
        )
    second[1].metric(
        "Market share of added",
        shown_value(scenario.new_market_share_pct, 1, " %"),
        help="Mean Huff market share of the pharmacies added in this scenario",
    )


def render_factor_comparison(baseline: PointScore, scenario: PointScore) -> None:
    for factor, label in FACTOR_LABELS.items():
        before = baseline.contributions.get(factor, 0.0)
        after = scenario.contributions.get(factor, 0.0)
        st.write(f"{label}: {before:.2f} → {after:.2f} points ({after - before:+.2f})")

def render_pharmacy_selection(
    selected: dict | None,
    model: CityModel,
    scenario: Scenario,
) -> None:
    """Show details and removal control for a selected existing pharmacy."""
    if selected is None:
        return

    pharmacy_id = selected.get("id")

    if pharmacy_id is None:
        st.warning("Could not identify the selected pharmacy.")
        return

    matches = model.pharmacies[model.pharmacies["id"] == pharmacy_id]

    if matches.empty:
        st.warning("Could not find the selected pharmacy.")
        return

    pharmacy = matches.iloc[0]

    st.subheader("Existing pharmacy")
    st.write(f"**{pharmacy['name']}**")
    st.write(
        f"Pharmacy ID: `{pharmacy_id}` · "
        f"{pharmacy['lat']:.5f}, {pharmacy['lon']:.5f}"
    )

    if pharmacy_id in scenario.removed:
        st.info("This pharmacy has already been removed from the scenario.")
        return

    if st.button(
        "Remove existing pharmacy",
        key=f"remove_existing_{pharmacy_id}",
        type="primary",
    ):
        scenario.removed.append(int(pharmacy_id))
        clear_selection()
        st.rerun()

def render_selection(
    selected: dict | None,
    model: CityModel,
    heatmap: pd.DataFrame,
    scenario: Scenario,
    weights: Weights,
) -> None:
    st.subheader("Place a simulated pharmacy")
    if selected is None:
        st.info("Click a cell on the map, then add a simulated pharmacy there.")
        return
    matches = heatmap[heatmap.h3_index == selected.get("h3_index")]
    if matches.empty:
        st.warning("Could not find the selected cell.")
        return
    row = matches.iloc[0]
    location = Location(lat=float(row.lat), lon=float(row.lon))
    baseline = score_location(location, scenario.radius_m, weights, model=model)
    after = model.score_location(
        location, scenario.radius_m, weights, pharmacy_xy=network_xy(model, scenario)
    )

    st.write(f"**Selected cell:** `{row.h3_index}` ({location.lat:.5f}, {location.lon:.5f})")
    baseline_col, scenario_col = st.columns(2)
    baseline_col.metric("Need index today", f"{baseline.index:.1f} / 100")
    scenario_col.metric(
        "Need index in scenario",
        f"{after.index:.1f} / 100",
        delta=shown_delta(baseline.index, after.index, 1),
        delta_color="inverse",
    )
    st.write(
        f"Residents newly served: **{baseline.newly_served:,.0f}** · "
        f"nearest pharmacy today: **{baseline.distance_m:,.0f} m** · "
        f"market share here: **{baseline.market_share_pct:.1f} %**"
    )
    with st.expander("Compare factor contributions"):
        render_factor_comparison(baseline, after)

    if location in scenario.added:
        if st.button("Remove simulated pharmacy here", key="remove_selected", type="primary"):
            scenario.added.remove(location)
            clear_selection()
            st.rerun()
    elif st.button("Add simulated pharmacy here", key="add_selected", type="primary"):
        scenario.added.append(location)
        clear_selection()
        st.rerun()


def render_scenario_controls(scenario: Scenario) -> None:
    st.subheader("Your simulated pharmacies")
    if not scenario.added:
        st.caption("No simulated pharmacies have been placed yet.")
    for number, location in enumerate(scenario.added, 1):
        left, right = st.columns([4, 1])
        left.write(f"**Pharmacy {number}**: {location.lat:.5f}, {location.lon:.5f}")
        if right.button("Remove", key=f"remove_simulated_{number}"):
            scenario.added.pop(number - 1)
            clear_selection()
            st.rerun()
    if st.button("Reset scenario",disabled=not (scenario.added or scenario.removed),):
        st.session_state[SCENARIO_KEY] = Scenario()
        clear_selection()
        st.rerun()


st.title("Sofia Site Twin")
districts = districts_geojson()

scenario_mode = (
    st.session_state.get(TAB_KEY, "Recommendations") == "What-if scenario"
)

radius, slider_weights, detail, shading, shown = sidebar_inputs(
    districts is not None,
    scenario_mode=scenario_mode,
)

if not scenario_mode:
    st.session_state[RECOMMENDATION_DETAIL_KEY] = detail
    st.session_state[RECOMMENDATION_SHADING_KEY] = shading

try:
    weights = Weights(**slider_weights)
except ValueError as error:
    st.warning(f"Adjust the weights: {error}")
    st.stop()

model = default_model()
scenario = session_scenario()
scenario.radius_m = radius
scenario.weights = weights
result = recommend(radius, weights, model=model)
simulation = simulate(scenario, model=model)

map_column, panel_column = st.columns([3, 2])
with map_column:
    visible = map_layers(model, result, simulation, scenario, detail, shading, shown, districts)

    picked_cell, picked_pharmacy = render_map(visible,detail,view_centre(model.cells, detail),)
    if picked_cell is not None:
        st.session_state[SELECTED_KEY] = picked_cell
        st.session_state[SELECTED_PHARMACY_KEY] = None
    elif picked_pharmacy is not None:
        st.session_state[SELECTED_PHARMACY_KEY] = picked_pharmacy
        st.session_state[SELECTED_KEY] = None

with panel_column:
    recommendations_tab, scenario_tab = st.tabs(
        ["Recommendations", "What-if scenario"],
        key=TAB_KEY,on_change=handle_tab_change,
        )
    with recommendations_tab:
        render_recommendations(result.top, focus)
        st.download_button(
            "Download as GeoPackage",
            data=recommendations_geopackage(result),
            file_name="sofia-pharmacy-need.gpkg",
            mime="application/geopackage+sqlite3",
        )
with scenario_tab:
    render_kpis(simulation.baseline, simulation.scenario)

    if detail == CELLS:
        selected_pharmacy = st.session_state.get(SELECTED_PHARMACY_KEY)

        if selected_pharmacy is not None:
            render_pharmacy_selection(
                selected_pharmacy,
                model,
                scenario,
            )
        else:
            render_selection(
                st.session_state.get(SELECTED_KEY),
                model,
                result.heatmap,
                scenario,
                weights,
            )
    else:
        st.info("Switch the map detail to Cells to place a simulated pharmacy.")

    st.divider()
    render_scenario_controls(scenario)
