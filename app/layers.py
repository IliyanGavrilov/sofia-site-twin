
import numpy as np
import pandas as pd
import pydeck as pdk

from sitetwin.domain import Location

NEED = "Need index"
SCENARIO_NEED = "Scenario need index"
POPULATION = "Population"

INDEX_MAX = 100
POPULATION_QUANTILE = 0.98
FILL_ALPHA = 170
NEED_RAMP = np.array([(255, 255, 204), (254, 178, 76), (240, 59, 32), (128, 0, 38)])
POPULATION_RAMP = np.array([(239, 243, 255), (158, 202, 225), (49, 130, 189), (8, 48, 107)])
SCENARIO_PHARMACY_COLOUR = [0, 150, 220, 240]
OUTLINE_COLOUR = [30, 30, 30, 255]
DISTRICT_COLOUR = [60, 60, 60, 200]
SCENARIO_PHARMACY_RADIUS_M = 55
MIN_PIXELS = 4
LINE_WIDTH_PX = 2
TOOLTIP = {"text": "{tooltip}"}


def ramp_colours(values: pd.Series,ramp: np.ndarray,upper: float,) -> list[list[int]]:
    """Return an RGBA colour for every value along a colour ramp."""
    position = np.linspace(0, max(upper, 1), len(ramp))
    channels = [np.interp(values, position, ramp[:, channel])for channel in range(ramp.shape[1])]

    alpha = np.full(len(values), FILL_ALPHA)
    return np.column_stack([*channels, alpha]).astype(int).tolist()


def shade(values: pd.Series,shading: str,) -> list[list[int]]:
    if shading in (NEED, SCENARIO_NEED):
        return ramp_colours(values, NEED_RAMP, INDEX_MAX)
    upper= values.quantile(POPULATION_QUANTILE)
    return ramp_colours(values, POPULATION_RAMP, upper)


def cell_layer(heatmap: pd.DataFrame,residents: pd.Series,shading: str,) -> pdk.Layer:
    """Display baseline cells and allow the user to select one."""
    values = heatmap["index"] if shading == NEED else residents
    data = pd.DataFrame(
        {
            "h3_index": heatmap.h3_index,
            "colour": shade(values, shading),
            "tooltip": [
                (
                    f"Need index {row.index:.0f}\n"
                    f"Residents {people:,.0f}\n"
                    f"Unserved residents {row.unserved:,.0f}\n"
                    f"Nearest pharmacy {row.distance:,.0f} m\n"
                    f"Market share {row.market_share:.1f}%"
                )
                for row, people in zip(
                    heatmap.itertuples(),
                    residents,
                    strict=True,
                )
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


def scenario_cell_layer(simulated_cells: pd.DataFrame,shading: str,) -> pdk.Layer:
    """Display cells using the recalculated scenario results."""
    if shading == SCENARIO_NEED: values = simulated_cells["index_scenario"]
    else: values = simulated_cells["residents"]

    data = pd.DataFrame(
        {
            "h3_index": simulated_cells["h3_index"],
            "colour": shade(values, shading),
            "tooltip": [
                (
                    f"Scenario need index {row.index_scenario:.0f}\n"
                    f"Residents {row.residents:,.0f}\n"
                    f"Distance to pharmacy {row.dist_scenario_m:,.0f} m\n"
                    f"Service status: {row.status}"
                )
                for row in simulated_cells.itertuples()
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


def district_fill_layer(districts: dict,summary: pd.DataFrame,shading: str,) -> pdk.Layer:
    """Shade district polygons by baseline need or population density."""
    values = (summary["need_index"] if shading == NEED else summary["density_per_km2"])
    colours = dict(zip(summary.index,shade(values, shading),strict=True,))
    features = []
    for feature in districts["features"]:
        district_id = feature["id"]
        if district_id not in summary.index:
            continue
        row = summary.loc[district_id]
        tooltip = (
            f"{feature['properties']['name']}\n"
            f"Residents {row.residents:,.0f}\n"
            f"Density {row.density_per_km2:,.0f} per km²\n"
            f"Need index {row.need_index:.0f}"
        )
        properties = {
            "colour": colours[district_id],
            "tooltip": tooltip,
        }
        features.append(
            {
                **feature,
                "properties": properties,
            }
        )
    return pdk.Layer(
        "GeoJsonLayer",
        {
            "type": "FeatureCollection",
            "features": features,
        },
        id="district-fill",
        filled=True,
        stroked=False,
        get_fill_color="properties.colour",
        pickable=False,
    )

def scenario_pharmacy_layer(added: list[Location],) -> pdk.Layer:
    """Display only hypothetical pharmacies added to this scenario."""
    data = pd.DataFrame(
        {
            "lat": [location.lat for location in added],
            "lon": [location.lon for location in added],
            "tooltip": [
                f"Simulated pharmacy #{number}"
                for number in range(1, len(added) + 1)
            ],
        },
        columns=["lat", "lon", "tooltip"],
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
        pickable=False,
    )


def district_outline_layer(districts: dict,) -> pdk.Layer:
    return pdk.Layer(
        "GeoJsonLayer",
        districts,
        id="district-outlines",
        stroked=True,
        filled=False,
        get_line_color=DISTRICT_COLOUR,
        line_width_min_pixels=LINE_WIDTH_PX,
        pickable=False,
    )
