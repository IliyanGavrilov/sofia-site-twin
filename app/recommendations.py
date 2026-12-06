from collections.abc import Callable

import pandas as pd
import streamlit as st

from app.labels import FACTOR_LABELS
from sitetwin.domain import Recommendation

CHART_HEIGHT_PX = 180


def render_recommendations(
    top: list[Recommendation], focus: Callable[[float, float], None]
) -> None:
    """Ranked picks with factor breakdown; each can recentre the map."""
    st.subheader("Recommended locations")
    for rank, rec in enumerate(top, 1):
        score = rec.score
        with st.container(border=True):
            st.markdown(
                f"**#{rank}** - need index **{score.index:.1f}** / 100  \n"
                f"{score.newly_served:,.0f} newly served residents · "
                f"nearest pharmacy {score.distance_m:,.0f} m · "
                f"Huff market share {score.market_share_pct:.1f}%"
            )
            points = pd.Series(
                {FACTOR_LABELS[factor]: value for factor, value in score.contributions.items()},
                name="Index points",
            )
            st.bar_chart(points, horizontal=True, height=CHART_HEIGHT_PX)
            st.button(
                "Centre map here",
                key=f"focus_{rank}",
                on_click=focus,
                args=(score.location.lat, score.location.lon),
            )
