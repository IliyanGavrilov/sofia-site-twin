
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

from sitetwin.api import (  # noqa: E402
    default_model,
    recommend,
    score_location,
    simulate,
)
from sitetwin.config import (  # noqa: E402
    ALLOWED_RADII_M,
    DEFAULT_RADIUS_M,
    DEFAULT_WEIGHTS,
    SOFIA_CENTRE,
)
from sitetwin.domain import Location, Scenario, Weights  # noqa: E402
from sitetwin.model.districts import district_summary  # noqa: E402
from sitetwin.model.scenario import network_xy  # noqa: E402


OGC_API_URL_ENV = "OGC_API_URL"
DISTRICTS = "Districts"
CELLS = "Cells"
DETAIL_KEY = "map_detail"
SCENARIO_KEY = "map_scenario"
SELECTED_KEY = "map_selected_object"
MAP_KEY = "site_map"
LEVEL_ZOOM = {DISTRICTS: 9.5,CELLS: 13,}
FOCUS_ZOOM = 15
MAP_HEIGHT_PX = 650

ATTRIBUTION = "Map data © OpenStreetMap contributors, basemap © CARTO"

SHADING_OPTIONS = (layers.NEED,layers.SCENARIO_NEED,layers.POPULATION,)

st.set_page_config(
    page_title="Sofia Site Twin",
    layout="wide",
)


@st.cache_data(ttl=3600)
def load_districts(base_url: str) -> dict | None:
    try:
        return fetch_collection(base_url, "districts")
    except (requests.RequestException, ValueError):
        return None


def get_scenario() -> Scenario:
    """Get the scenario stored in the current Streamlit session."""
    if SCENARIO_KEY not in st.session_state:
        st.session_state[SCENARIO_KEY] = Scenario()

    return st.session_state[SCENARIO_KEY]


def sidebar_inputs(
    has_districts: bool,
) -> tuple[int, dict[str, float], str, str, bool]:
    with st.sidebar:
        st.header("Simulation settings")

        radius = st.selectbox(
            "Service radius (m)",
            ALLOWED_RADII_M,
            index=ALLOWED_RADII_M.index(DEFAULT_RADIUS_M),
        )

        st.subheader("Factor weights")

        weights = {
            factor: st.slider(
                label,
                min_value=0.0,
                max_value=1.0,
                value=DEFAULT_WEIGHTS[factor],
                step=0.05,
                key=f"w_{factor}",
            )
            for factor, label in FACTOR_LABELS.items()
        }

        st.subheader("Map")

        detail = CELLS

        if has_districts:
            detail = st.radio(
                "Map detail",
                (DISTRICTS, CELLS),
                horizontal=True,
                key=DETAIL_KEY,
            )

        if detail == CELLS:
            shading = st.radio(
                "Shade cells by",
                SHADING_OPTIONS,
                index=0,
            )
        else:
            shading = st.radio(
                "Shade districts by",
                (layers.NEED, layers.POPULATION),
            )

        show_outlines = st.checkbox(
            "District outlines",
            value=True,
        )

    return radius, weights, detail, shading, show_outlines


def districts_geojson() -> dict | None:
    url = os.environ.get(OGC_API_URL_ENV)

    if not url:
        return None

    districts = load_districts(url)

    if districts is None:
        st.warning(
            "District layers are unavailable: the OGC API did not respond."
        )

    return districts


def map_layers(
    model,
    result,
    simulation,
    scenario: Scenario,
    detail: str,
    shading: str,
    show_outlines: bool,
    districts: dict | None,
) -> list[pdk.Layer]:
    """Build the visible map layers.

    Existing pharmacies are deliberately not displayed. They remain in
    the model and are still used by the baseline and scenario calculations.
    """
    visible = []

    if detail == DISTRICTS:
        if districts is not None:
            summary = district_summary(model, result.heatmap)
            visible.append(
                layers.district_fill_layer(
                    districts,
                    summary,
                    shading,
                )
            )
    else:
        if shading == layers.SCENARIO_NEED:
            visible.append(
                layers.scenario_cell_layer(
                    simulation.cells,
                    shading,
                )
            )
        else:
            visible.append(
                layers.cell_layer(
                    result.heatmap,
                    model.cells.residents,
                    shading,
                )
            )
        if scenario.added:
            visible.append(
                layers.scenario_pharmacy_layer(scenario.added)
            )

    if show_outlines and districts is not None:
        visible.append(
            layers.district_outline_layer(districts)
        )

    return visible


def view_centre(
    cells: pd.DataFrame,
    detail: str,
) -> tuple[float, float]:
    if detail == CELLS:
        return SOFIA_CENTRE

    return (
        (cells.lat.min() + cells.lat.max()) / 2,
        (cells.lon.min() + cells.lon.max()) / 2,
    )


def selected_from_event(event) -> dict | None:
    """Read only a selected H3 cell from the map event."""
    if event is None:
        return None

    selection = getattr(event, "selection", None)

    if selection is None:
        return None

    objects = getattr(selection, "objects", None)

    if not objects:
        return None

    selected_cells = objects.get("cells", [])

    if not selected_cells:
        return None

    return selected_cells[0]


def render_map(
    visible: list[pdk.Layer],
    detail: str,
    centre: tuple[float, float],
) -> dict | None:
    lat, lon = centre

    deck = pdk.Deck(
        layers=visible,
        initial_view_state=pdk.ViewState(
            latitude=lat,
            longitude=lon,
            zoom=LEVEL_ZOOM[detail],
        ),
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

    return selected_from_event(event)


def format_number(
    value: float | None,
    suffix: str = "",
) -> str:
    if value is None or pd.isna(value):
        return "N/A"

    if value == float("inf") or value == float("-inf"):
        return "N/A"

    return f"{value:,.1f}{suffix}"


def render_kpis(simulation) -> None:
    """Compare city-wide baseline KPIs with the current scenario."""
    st.subheader("City-wide scenario impact")

    baseline = simulation.baseline
    updated = simulation.scenario

    metrics = [
        (
            "Unserved residents",
            baseline.unserved_residents,
            updated.unserved_residents,
            "",
        ),
        (
            "Mean distance to pharmacy",
            baseline.mean_distance_m,
            updated.mean_distance_m,
            " m",
        ),
        (
            "Residents per pharmacy",
            baseline.residents_per_pharmacy,
            updated.residents_per_pharmacy,
            "",
        ),
    ]

    columns = st.columns(3)

    for column, (label, before, after, suffix) in zip(
        columns,
        metrics,
        strict=True,
    ):
        difference = after - before

        with column:
            st.metric(
                label,
                format_number(after, suffix),
                delta=format_number(difference, suffix),
                delta_color="inverse",
                help=(
                    f"Baseline: {format_number(before, suffix)}. "
                    "A negative difference is an improvement for "
                    "these three metrics."
                ),
            )

    st.caption(
        "Average market share of added pharmacies: "
        f"{format_number(updated.new_market_share_pct, '%')}"
    )


def find_cell(
    frame: pd.DataFrame,
    h3_index: str,
) -> pd.Series | None:
    if h3_index is None:
        return None

    matches = frame.loc[
        frame["h3_index"].astype(str) == str(h3_index)
    ]

    if matches.empty:
        return None

    return matches.iloc[0]


def render_factor_comparison(
    baseline_score,
    scenario_score,
) -> None:
    """Show how each weighted factor changes for the selected location."""
    st.markdown("**Factor contributions**")

    baseline_contributions = baseline_score.contributions
    scenario_contributions = scenario_score.contributions

    for factor, label in FACTOR_LABELS.items():
        before = baseline_contributions.get(factor, 0.0)
        after = scenario_contributions.get(factor, 0.0)

        st.write(
            f"{label}: "
            f"{before:.2f} → {after:.2f} points "
            f"({after - before:+.2f})"
        )


def render_selection(
    selected: dict | None,
    model,
    result,
    scenario: Scenario,
    radius: int,
    weights: Weights,
) -> None:
    st.subheader("Place a simulated pharmacy")

    if selected is None:
        st.info(
            "Click a cell on the map to inspect it. "
            "Then use the button below the cell details to place "
            "a simulated pharmacy there."
        )
        return

    h3_index = selected.get("h3_index")
    row = find_cell(result.heatmap, h3_index)

    if row is None:
        st.warning("Could not find the selected cell.")
        return

    location = Location(
        lat=float(row.lat),
        lon=float(row.lon),
    )

    st.write(f"**Selected cell:** `{h3_index}`")
    st.write(
        f"Coordinates: {location.lat:.5f}, {location.lon:.5f}"
    )
    baseline_score = score_location(
        location,
        radius_m=radius,
        weights=weights,
        model=model,
    )
    scenario_pharmacy_xy = network_xy(model, scenario)

    scenario_score = model.score_location(
        location,
        radius,
        weights,
        pharmacy_xy=scenario_pharmacy_xy,
    )

    baseline_col, scenario_col = st.columns(2)

    with baseline_col:
        st.metric(
            "Baseline need index",
            f"{baseline_score.index:.1f} / 100",
        )

    with scenario_col:
        st.metric(
            "Scenario need index",
            f"{scenario_score.index:.1f} / 100",
            delta=f"{scenario_score.index - baseline_score.index:+.1f}",
            delta_color="inverse",
        )

    st.write(
        f"Residents potentially newly served: "
        f"**{baseline_score.newly_served:,.0f}**"
    )
    st.write(
        f"Distance to nearest baseline pharmacy: "
        f"**{baseline_score.distance_m:,.0f} m**"
    )
    st.write(
        f"Market share at this location: "
        f"**{baseline_score.market_share_pct:.1f}%**"
    )

    with st.expander("Compare factor contributions"):
        render_factor_comparison(
            baseline_score,
            scenario_score,
        )

    
    if location in scenario.added:
        st.success(
            "A simulated pharmacy already exists at this location."
        )

        if st.button(
            "Remove simulated pharmacy here",
            key="remove_selected_cell",
            type="primary",
        ):
            scenario.added.remove(location)
            st.session_state[SELECTED_KEY] = None
            st.rerun()

    else:
        if st.button(
            "Add simulated pharmacy here",
            key="add_selected_cell",
            type="primary",
        ):
            scenario.added.append(location)
            st.session_state[SELECTED_KEY] = None
            st.rerun()



def render_scenario_controls(
    scenario: Scenario,
) -> None:
    st.subheader("Your simulated pharmacies")

    if not scenario.added:
        st.caption("No simulated pharmacies have been placed yet.")
    else:
        for index, location in enumerate(
            scenario.added,
            start=1,
        ):
            left, right = st.columns([4, 1])

            with left:
                st.write(
                    f"**Pharmacy {index}** — "
                    f"{location.lat:.5f}, {location.lon:.5f}"
                )

            with right:
                if st.button(
                    "Remove",
                    key=f"remove_simulated_{index}",
                ):
                    scenario.added.pop(index - 1)
                    st.session_state[SELECTED_KEY] = None
                    st.rerun()

    if st.button(
        "Reset scenario",
        key="reset_scenario",
        disabled=not scenario.added,
    ):
        st.session_state[SCENARIO_KEY] = Scenario()
        st.session_state[SELECTED_KEY] = None
        st.rerun()


st.title("Sofia Site Twin")
st.write(
    "Explore how adding hypothetical pharmacies changes pharmacy "
    "accessibility across Sofia. Select a cell on the map to place one."
)

districts = districts_geojson()

radius, slider_weights, detail, shading, show_outlines = sidebar_inputs(
    districts is not None
)

try:
    weights = Weights(**slider_weights)
except ValueError as error:
    st.sidebar.warning(f"Adjust the weights: {error}")
    st.stop()

model = default_model()
scenario = get_scenario()

scenario.radius_m = radius
scenario.weights = weights

result = recommend(
    radius,
    weights,
    model=model,
)
simulation = simulate(
    scenario,
    model=model,
)

map_column, panel_column = st.columns([3, 2])

with map_column:
    visible = map_layers(
        model,
        result,
        simulation,
        scenario,
        detail,
        shading,
        show_outlines,
        districts,
    )

    selected = render_map(
        visible,
        detail,
        view_centre(model.cells, detail),
    )

    if selected is not None:
        st.session_state[SELECTED_KEY] = selected

with panel_column:
    render_kpis(simulation)

    if detail == CELLS:
        render_selection(
            st.session_state.get(SELECTED_KEY),
            model,
            result,
            scenario,
            radius,
            weights,
        )
    else:
        st.info(
            "Switch the map detail to Cells to select a location "
            "and place a simulated pharmacy."
        )

    st.divider()

    render_scenario_controls(scenario)