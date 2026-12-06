import numpy as np
import pandas as pd

from sitetwin.config import RECOMMENDATION_COUNT, RECOMMENDATION_SPACING_M
from sitetwin.domain import Location, Recommendation, RecommendationResult, Weights
from sitetwin.model.need_index import CityModel, point_score


def spaced_top(xy: np.ndarray, order: np.ndarray, count: int, spacing_m: float) -> list[int]:
    """First ``count`` positions of ``order`` that are at least ``spacing_m`` apart."""
    picked: list[int] = []
    for i in order:
        if all(np.hypot(*(xy[i] - xy[j])) >= spacing_m for j in picked):
            picked.append(i)
            if len(picked) == count:
                break
    return picked


def recommend(
    model: CityModel,
    radius_m: int,
    weights: Weights,
    count: int = RECOMMENDATION_COUNT,
    spacing_m: float = RECOMMENDATION_SPACING_M,
) -> RecommendationResult:
    """Heatmap of the need index and the best cells with commercial premises."""
    scored = model.score_cells(radius_m, weights)
    candidates = scored[scored.commercial > 0].sort_values("index", ascending=False, kind="stable")
    top = [
        to_recommendation(scored.loc[i])
        for i in spaced_top(model.cell_xy, candidates.index.to_numpy(), count, spacing_m)
    ]
    return RecommendationResult(heatmap=scored, top=top)


def to_recommendation(row: pd.Series) -> Recommendation:
    contributions = row.filter(like="_points")
    return Recommendation(
        h3_index=row["h3_index"],
        score=point_score(Location(row["lat"], row["lon"]), row, contributions),
    )
