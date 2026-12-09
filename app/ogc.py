
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests

DEFAULT_LIMIT = 5000
TIMEOUT_S = 10
MAX_PAGES = 1000


def _next_page_url(base_url: str, href: str) -> str:
    """Resolve a next link while retaining the configured service host."""
    resolved = urljoin(base_url.rstrip("/") + "/", href)
    target = urlsplit(resolved)
    base = urlsplit(base_url)
    return urlunsplit(
        (
            base.scheme,
            base.netloc,
            target.path,
            target.query,
            target.fragment,
        )
    )


def fetch_collection(
    base_url: str,
    collection: str,
    bbox: tuple[float, float, float, float] | None = None,
    limit: int = DEFAULT_LIMIT,
) -> dict:
    """Fetch all pages of an OGC API - Features collection."""
    if limit < 1:
        raise ValueError("limit must be positive")

    url = (
        f"{base_url.rstrip('/')}/collections/"
        f"{collection}/items"
    )

    params: dict[str, str | int] = {
        "f": "json",
        "limit": limit,
    }

    if bbox is not None:
        params["bbox"] = ",".join(map(str, bbox))

    features: list[dict] = []
    first_page: dict | None = None
    seen_urls: set[str] = set()

    with requests.Session() as session:
        for _ in range(MAX_PAGES):
            response = session.get(
                url,
                params=params,
                timeout=TIMEOUT_S,
            )
            response.raise_for_status()
            page = response.json()

            if not isinstance(page, dict) or "features" not in page:
                raise ValueError(
                    f"Invalid GeoJSON FeatureCollection for {collection}"
                )

            if first_page is None:
                first_page = page.copy()

            features.extend(page["features"])

            next_links = [
                link["href"]
                for link in page.get("links", [])
                if link.get("rel") == "next" and link.get("href")
            ]

            if not next_links:
                break

            next_url = _next_page_url(base_url, next_links[0])

            if next_url in seen_urls:
                raise RuntimeError(
                    f"Repeated pagination link while fetching {collection}"
                )

            seen_urls.add(next_url)
            url = next_url
            params = {}
        else:
            raise RuntimeError(
                f"Exceeded {MAX_PAGES} pages while fetching {collection}"
            )

    if first_page is None:
        return {
            "type": "FeatureCollection",
            "features": [],
        }

    first_page["features"] = features
    first_page["numberReturned"] = len(features)
    first_page["links"] = [
        link
        for link in first_page.get("links", [])
        if link.get("rel") != "next"
    ]

    return first_page
