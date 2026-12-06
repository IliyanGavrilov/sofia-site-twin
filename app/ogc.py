import requests

DEFAULT_LIMIT = 1000
TIMEOUT_S = 10


def fetch_collection(
    base_url: str,
    collection: str,
    bbox: tuple[float, float, float, float] | None = None,
    limit: int = DEFAULT_LIMIT,
) -> dict:
    """GeoJSON FeatureCollection of an OGC API - Features collection."""
    params: dict[str, str | int] = {"f": "json", "limit": limit}
    if bbox is not None:
        params["bbox"] = ",".join(map(str, bbox))
    response = requests.get(
        f"{base_url.rstrip('/')}/collections/{collection}/items", params=params, timeout=TIMEOUT_S
    )
    response.raise_for_status()
    return response.json()
