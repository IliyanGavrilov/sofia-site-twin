ALLOWED_RADII_M = (300, 500, 800)
DEFAULT_RADIUS_M = 500

H3_RESOLUTION = 9
STORAGE_SRID = 4326
METRIC_SRID = 32635

# Lon/lat envelope of the 24 districts with a small margin; rejects coordinates outside the city.
SOFIA_BOUNDS = (23.00, 42.40, 23.70, 42.92)
SOFIA_CENTRE = (42.6977, 23.3219)

HUFF_EXPONENT = 2.0
HUFF_RADIUS_M = 2000.0
# Mean distance from a resident of a res-9 cell to the cell centre; caps utility at d -> 0.
HUFF_MIN_DISTANCE_M = 100.0

STOP_RADIUS_M = 300.0

RECOMMENDATION_COUNT = 5
RECOMMENDATION_SPACING_M = 500.0

DEFAULT_WEIGHTS = {
    "unserved": 0.40,
    "distance": 0.25,
    "market_share": 0.20,
    "transit": 0.10,
    "commercial": 0.05,
}
