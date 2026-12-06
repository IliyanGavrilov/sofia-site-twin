from dataclasses import dataclass, field

import pandas as pd

from sitetwin.config import ALLOWED_RADII_M, DEFAULT_RADIUS_M, DEFAULT_WEIGHTS, SOFIA_BOUNDS

FACTORS = tuple(DEFAULT_WEIGHTS)


def check_radius(radius_m: int) -> int:
    """Return ``radius_m`` if it is one of the configured service radii."""
    if radius_m not in ALLOWED_RADII_M:
        raise ValueError(f"radius must be one of {ALLOWED_RADII_M} m, got {radius_m}")
    return radius_m


@dataclass(frozen=True)
class Location:
    """A point in Sofia in WGS84."""

    lat: float
    lon: float

    def __post_init__(self) -> None:
        lon_min, lat_min, lon_max, lat_max = SOFIA_BOUNDS
        if not (lat_min <= self.lat <= lat_max and lon_min <= self.lon <= lon_max):
            raise ValueError(f"({self.lat}, {self.lon}) is outside Sofia")


@dataclass(frozen=True)
class Weights:
    """Weights of the need-index factors, each in [0, 1]."""

    unserved: float = DEFAULT_WEIGHTS["unserved"]
    distance: float = DEFAULT_WEIGHTS["distance"]
    market_share: float = DEFAULT_WEIGHTS["market_share"]
    transit: float = DEFAULT_WEIGHTS["transit"]
    commercial: float = DEFAULT_WEIGHTS["commercial"]

    def __post_init__(self) -> None:
        values = self.as_dict()
        for name, value in values.items():
            if not 0 <= value <= 1:
                raise ValueError(f"weight {name} must be in [0, 1], got {value}")
        if sum(values.values()) == 0:
            raise ValueError("at least one weight must be positive")

    def as_dict(self) -> dict[str, float]:
        return {name: getattr(self, name) for name in FACTORS}

    def normalised(self) -> dict[str, float]:
        """Weights rescaled to sum to 1, so the index stays within 0-100."""
        values = self.as_dict()
        total = sum(values.values())
        return {name: value / total for name, value in values.items()}


@dataclass
class Scenario:
    """A what-if change to the pharmacy network; lives only in the user's session."""

    added: list[Location] = field(default_factory=list)
    removed: list[int] = field(default_factory=list)
    radius_m: int = DEFAULT_RADIUS_M
    weights: Weights = field(default_factory=Weights)

    def __post_init__(self) -> None:
        check_radius(self.radius_m)


@dataclass
class Kpis:
    """KPI_01-KPI_04 for one state of the network."""

    unserved_residents: float
    mean_distance_m: float
    residents_per_pharmacy: float
    new_market_share_pct: float | None = None


@dataclass
class ScenarioResult:
    """Baseline and scenario KPIs plus the scenario's per-cell state."""

    baseline: Kpis
    scenario: Kpis
    cells: pd.DataFrame


@dataclass
class PointScore:
    """Need index of one location with its per-factor contributions in index points."""

    location: Location
    index: float
    contributions: dict[str, float]
    newly_served: float
    distance_m: float
    market_share_pct: float


@dataclass
class Recommendation:
    """A recommended cell for a new pharmacy and the numbers behind it."""

    h3_index: str
    score: PointScore


@dataclass
class RecommendationResult:
    """Need index of every cell (the heatmap) and the top recommended cells."""

    heatmap: pd.DataFrame
    top: list[Recommendation]
