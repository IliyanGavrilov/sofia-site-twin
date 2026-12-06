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
from sitetwin import recommend  # noqa: E402
from sitetwin.api import default_model  # noqa: E402
from sitetwin.config import ALLOWED_RADII_M, DEFAULT_RADIUS_M, DEFAULT_WEIGHTS, SOFIA_CENTRE  # noqa: E402
from sitetwin.domain import Weights  # noqa: E402
from sitetwin.export import recommendations_geopackage  # noqa: E402
from sitetwin.model.districts import district_summary  # noqa: E402

OGC_API_URL_ENV = "OGC_API_URL"
DISTRICTS = "Districts"
CELLS = "Cells"
DETAIL_KEY = "map_detail"
FOCUS_KEY = "map_focus"
LEVEL_ZOOM = {DISTRICTS: 9.5, CELLS: 13}
FOCUS_ZOOM = 15
MAP_HEIGHT_PX = 650
ATTRIBUTION = "Map data © OpenStreetMap contributors, basemap © CARTO"
SHADING_OPTIONS = (layers.NEED, layers.POPULATION, "None")
LAYER_TOGGLES = ("Pharmacies", "Recommendations", "District outlines")

st.set_page_config(page_title="Sofia Site Twin", layout="wide")


@st.cache_data(ttl=3600)
def load_districts(base_url: str) -> dict | None:
    try:
        return fetch_collection(base_url, "districts")
    except requests.RequestException:
        return None


def focus(lat: float, lon: float) -> None:
    st.session_state[FOCUS_KEY] = (lat, lon)
    st.session_state[DETAIL_KEY] = CELLS


def sidebar_inputs(has_districts: bool) -> tuple[int, dict[str, float], str, str, dict[str, bool]]:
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
            detail = st.radio("Map detail", (DISTRICTS, CELLS), horizontal=True, key=DETAIL_KEY)
        shading = st.radio("Shade the map by", SHADING_OPTIONS)
        shown = {name: st.checkbox(name, value=True) for name in LAYER_TOGGLES}
    return radius, weights, detail, shading, shown


def districts_geojson() -> dict | None:
    if not (url := os.environ.get(OGC_API_URL_ENV)):
        return None
    districts = load_districts(url)
    if districts is None:
        st.warning("District layers are unavailable: the OGC API did not respond.")
    return districts


def map_layers(
    model, result, detail: str, shading: str, shown: dict[str, bool], districts: dict | None
) -> list[pdk.Layer]:
    visible = []
    if shading in (layers.NEED, layers.POPULATION):
        if detail == DISTRICTS:
            summary = district_summary(model, result.heatmap)
            visible.append(layers.district_fill_layer(districts, summary, shading))
        else:
            visible.append(layers.cell_layer(result.heatmap, model.cells.residents, shading))
    if shown["District outlines"] and districts is not None:
        visible.append(layers.district_outline_layer(districts))
    if shown["Pharmacies"] and detail == CELLS:
        visible.append(layers.pharmacy_layer(model.pharmacies))
    if shown["Recommendations"]:
        visible.extend(layers.recommendation_layers(result.top))
    return visible


def view_centre(cells: pd.DataFrame, detail: str) -> tuple[float, float]:
    if detail == CELLS:
        return st.session_state.get(FOCUS_KEY, SOFIA_CENTRE)
    return (cells.lat.min() + cells.lat.max()) / 2, (cells.lon.min() + cells.lon.max()) / 2


def render_map(visible: list[pdk.Layer], detail: str, centre: tuple[float, float]) -> None:
    focused = detail == CELLS and FOCUS_KEY in st.session_state
    lat, lon = centre
    zoom = FOCUS_ZOOM if focused else LEVEL_ZOOM[detail]
    deck = pdk.Deck(
        layers=visible,
        initial_view_state=pdk.ViewState(latitude=lat, longitude=lon, zoom=zoom),
        tooltip=layers.TOOLTIP,
        map_style=pdk.map_styles.CARTO_LIGHT,
    )
    st.pydeck_chart(deck, height=MAP_HEIGHT_PX)
    st.caption(ATTRIBUTION)


st.title("Sofia Site Twin")
districts = districts_geojson()
radius, slider_weights, detail, shading, shown = sidebar_inputs(districts is not None)

try:
    weights = Weights(**slider_weights)
except ValueError as error:
    st.warning(f"Adjust the weights: {error}")
    st.stop()

model = default_model()
result = recommend(radius, weights, model=model)

map_column, panel_column = st.columns([3, 2])
with map_column:
    visible = map_layers(model, result, detail, shading, shown, districts)
    render_map(visible, detail, view_centre(model.cells, detail))
with panel_column:
    render_recommendations(result.top, focus)
    st.download_button(
        "Download as GeoPackage",
        data=recommendations_geopackage(result),
        file_name="sofia-pharmacy-need.gpkg",
        mime="application/geopackage+sqlite3",
    )
