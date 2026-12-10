import numpy as np
import pandas as pd
import pydeck as pdk

from sitetwin.domain import Location, Recommendation

NEED = "Need index"
SCENARIO_NEED = "Scenario need index"
POPULATION = "Population"
INDEX_MAX = 100
POPULATION_QUANTILE = 0.98
FILL_ALPHA = 170
# Light yellow to dark red: low to high need.
NEED_RAMP = np.array([(255, 255, 204), (254, 178, 76), (240, 59, 32), (128, 0, 38)])
# Pale to dark blue: few to many residents.
POPULATION_RAMP = np.array([(239, 243, 255), (158, 202, 225), (49, 130, 189), (8, 48, 107)])
PHARMACY_COLOUR = [255, 255, 255, 240]
RECOMMENDATION_COLOUR = [0, 170, 90, 240]
SCENARIO_PHARMACY_COLOUR = [0, 150, 220, 240]
OUTLINE_COLOUR = [30, 30, 30, 255]
DISTRICT_COLOUR = [60, 60, 60, 200]
PHARMACY_RADIUS_M = 40
RECOMMENDATION_RADIUS_M = 110
SCENARIO_PHARMACY_RADIUS_M = 55
MIN_PIXELS = 4
RANK_LABEL_SIZE = 18
LINE_WIDTH_PX = 2
PHARMACY_OUTLINE_PX = 1
TOOLTIP = {"text": "{tooltip}"}


def ramp_colours(values: pd.Series, ramp: np.ndarray, upper: float) -> list[list[int]]:
    """RGBA colour per value along ``ramp``, saturating at ``upper``."""
    position = np.linspace(0, max(upper, 1), len(ramp))
    channels = [np.interp(values, position, ramp[:, c]) for c in range(ramp.shape[1])]
    alpha = np.full(len(values), FILL_ALPHA)
    return np.column_stack([*channels, alpha]).astype(int).tolist()


def shade(values: pd.Series, shading: str) -> list[list[int]]:
    if shading in (NEED, SCENARIO_NEED):
        return ramp_colours(values, NEED_RAMP, INDEX_MAX)
    return ramp_colours(values, POPULATION_RAMP, values.quantile(POPULATION_QUANTILE))


def cell_layer(heatmap: pd.DataFrame, residents: pd.Series, shading: str) -> pdk.Layer:
    values = heatmap["index"] if shading == NEED else residents
    data = pd.DataFrame(
        {
            "h3_index": heatmap.h3_index,
            "colour": shade(values, shading),
            "tooltip": [
                f"Need index {row.index:.0f}\nResidents {people:,.0f}\n"
                f"Unserved residents {row.unserved:,.0f}\n"
                f"Nearest pharmacy {row.distance:,.0f} m\nMarket share {row.market_share:.1f}%"
                for row, people in zip(heatmap.itertuples(), residents, strict=True)
            ],
        }
    )
    return pdk.Layer(
        "H3HexagonLayer",
        data,
        id="cells",
        get_hexagon="h3_index",
        get_fill_color="colour",
        extruded=False,
        stroked=False,
        pickable=True,
    )


def scenario_cell_layer(cells: pd.DataFrame, shading: str) -> pdk.Layer:
    """Cells shaded by the scenario's need index, or by residents."""
    values = cells["index_scenario"] if shading == SCENARIO_NEED else cells["residents"]
    data = pd.DataFrame(
        {
            "h3_index": cells.h3_index,
            "colour": shade(values, shading),
            "tooltip": [
                f"Scenario need index {row.index_scenario:.0f}\nResidents {row.residents:,.0f}\n"
                f"Nearest pharmacy {row.dist_scenario_m:,.0f} m\nService: {row.status}"
                for row in cells.itertuples()
            ],
        }
    )
    return pdk.Layer(
        "H3HexagonLayer",
        data,
        id="cells",
        get_hexagon="h3_index",
        get_fill_color="colour",
        extruded=False,
        stroked=False,
        pickable=True,
    )


def district_fill_layer(districts: dict, summary: pd.DataFrame, shading: str) -> pdk.Layer:
    """District polygons shaded by the aggregated need index or population density."""
    values = summary["need_index"] if shading == NEED else summary["density_per_km2"]
    colours = dict(zip(summary.index, shade(values, shading), strict=True))
    features = []
    for feature in districts["features"]:
        district_id = feature["id"]
        if district_id not in summary.index:
            continue
        row = summary.loc[district_id]
        tooltip = (
            f"{feature['properties']['name']}\nResidents {row.residents:,.0f} "
            f"({row.density_per_km2:,.0f} per km²)\nPharmacies {row.pharmacies:.0f}\n"
            f"Need index {row.need_index:.0f}"
        )
        properties = {"colour": colours[district_id], "tooltip": tooltip}
        features.append({**feature, "properties": properties})
    return pdk.Layer(
        "GeoJsonLayer",
        {"type": "FeatureCollection", "features": features},
        id="district-fill",
        filled=True,
        stroked=False,
        get_fill_color="properties.colour",
        pickable=True,
    )


def pharmacy_layer(pharmacies: pd.DataFrame) -> pdk.Layer:
    data = pharmacies.assign(tooltip=pharmacies.name,pharmacy_id=pharmacies.id,)
    return pdk.Layer(
        "ScatterplotLayer",
        data,
        id="pharmacies",
        get_position="[lon, lat]",
        get_radius=PHARMACY_RADIUS_M,
        radius_min_pixels=MIN_PIXELS,
        get_fill_color=PHARMACY_COLOUR,
        get_line_color=OUTLINE_COLOUR,
        stroked=True,
        line_width_min_pixels=PHARMACY_OUTLINE_PX,
        pickable=True,
    )


def scenario_pharmacy_layer(added: list[Location]) -> pdk.Layer:
    """Pharmacies added in the what-if scenario."""
    data = pd.DataFrame(
        {
            "lat": [location.lat for location in added],
            "lon": [location.lon for location in added],
            "tooltip": [f"Simulated pharmacy #{number}" for number in range(1, len(added) + 1)],
        }
    )
    return pdk.Layer(
        "ScatterplotLayer",
        data,
        id="scenario-pharmacies",
        get_position="[lon, lat]",
        get_radius=SCENARIO_PHARMACY_RADIUS_M,
        radius_min_pixels=MIN_PIXELS * 2,
        get_fill_color=SCENARIO_PHARMACY_COLOUR,
        get_line_color=OUTLINE_COLOUR,
        stroked=True,
        line_width_min_pixels=LINE_WIDTH_PX,
    )


def recommendation_layers(top: list[Recommendation]) -> list[pdk.Layer]:
    data = pd.DataFrame(
        {
            "lat": [rec.score.location.lat for rec in top],
            "lon": [rec.score.location.lon for rec in top],
            "rank": [str(rank) for rank in range(1, len(top) + 1)],
            "tooltip": [
                f"#{rank}: need index {rec.score.index:.0f}" for rank, rec in enumerate(top, 1)
            ],
        }
    )
    markers = pdk.Layer(
        "ScatterplotLayer",
        data,
        id="recommendations",
        get_position="[lon, lat]",
        get_radius=RECOMMENDATION_RADIUS_M,
        radius_min_pixels=MIN_PIXELS * 3,
        get_fill_color=RECOMMENDATION_COLOUR,
        get_line_color=OUTLINE_COLOUR,
        stroked=True,
        line_width_min_pixels=LINE_WIDTH_PX,
        pickable=True,
    )
    labels = pdk.Layer(
        "TextLayer",
        data,
        id="recommendation-ranks",
        get_position="[lon, lat]",
        get_text="rank",
        get_size=RANK_LABEL_SIZE,
        get_color=[255, 255, 255, 255],
    )
    return [markers, labels]


def district_outline_layer(districts: dict) -> pdk.Layer:
    return pdk.Layer(
        "GeoJsonLayer",
        districts,
        id="district-outlines",
        stroked=True,
        filled=False,
        get_line_color=DISTRICT_COLOUR,
        line_width_min_pixels=LINE_WIDTH_PX,
    )
