# Sofia Site Twin

[![CI](https://github.com/IliyanGavrilov/sofia-site-twin/actions/workflows/ci.yml/badge.svg)](https://github.com/IliyanGavrilov/sofia-site-twin/actions/workflows/ci.yml)
[![CodeQL](https://github.com/IliyanGavrilov/sofia-site-twin/actions/workflows/codeql.yml/badge.svg)](https://github.com/IliyanGavrilov/sofia-site-twin/actions/workflows/codeql.yml)
[![Security](https://github.com/IliyanGavrilov/sofia-site-twin/actions/workflows/security.yml/badge.svg)](https://github.com/IliyanGavrilov/sofia-site-twin/actions/workflows/security.yml)
![Python 3.13+](https://img.shields.io/badge/python-3.13%2B-blue)
![OGC API - Features](https://img.shields.io/badge/OGC-API%20Features-0A66C2)

An urban digital twin of Sofia that answers one question: **where should the next
pharmacy open?** It scores every part of the city with a 0-100 **need index**, lets you
test opening or closing pharmacies against today's network, and recommends the five
best locations - **with the numbers behind each pick**.

The city is modelled as a hexagonal [H3](https://h3geo.org/) grid (resolution 9, ~0.1 km²
per cell). Residents per cell are estimated from cadastre building data, completed with
newer OpenStreetMap buildings and calibrated to the 2021 census; existing pharmacies are the supply, and a Huff gravity model splits each
cell's residents between the pharmacies within walking reach.

## Layout

| Path | Purpose |
|------|---------|
| `sitetwin/api.py` | Public interface: `recommend()`, `score_location()`, `simulate()`. |
| `sitetwin/model/` | Need index, Huff model, recommendations, district totals and leave-one-out validation. Pure NumPy/SciPy, unit-testable without a database. |
| `sitetwin/domain.py`, `sitetwin/config.py` | Domain types (`Scenario`, `Weights`, `Recommendation`, ...) with input validation, and every tunable constant (radii, weights, H3 resolution). |
| `sitetwin/data.py` | The single data-access point: reads the prepared PostGIS tables into memory once. |
| `sitetwin/etl/` | Pipelines from the open data sources into PostGIS (`python -m sitetwin.etl`), and the database schema. |
| `app/` | Streamlit + pydeck interface - map layers, weights, recommendations, GeoPackage export. |
| `ogc/` | pygeoapi configuration publishing `cells`, `districts` and `facilities` as OGC API - Features. |
| `tests/` | pytest suite. |

## Prerequisites

- **[Python](https://www.python.org/) 3.13+**
- **[Git](https://git-scm.com/)** (to clone)
- [Docker](https://www.docker.com/) for the full stack (PostGIS + OGC API). The app also
  runs without it on a built-in synthetic sample.

## Setup

```bash
# 1. Clone
git clone https://github.com/IliyanGavrilov/sofia-site-twin.git
cd sofia-site-twin

# 2. Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\activate            # Windows (PowerShell/cmd)
# source .venv/bin/activate       # Linux / macOS

# 3. Install dependencies
pip install -r requirements-dev.txt    # app + tests
pip install -r requirements-geo.txt    # only to run the ingestion pipelines
```

## Running it

### Quick look, no database

```bash
SITETWIN_DATA=sample streamlit run app/main.py    # PowerShell: $env:SITETWIN_DATA="sample"
```

### Full stack

```bash
cp .env.example .env                   # then set a real password
docker compose up -d db                # PostGIS
docker compose run --rm etl            # download and load the open data (once)
docker compose up --build              # app, OGC API and database
```

| Service | Address |
|---------|---------|
| App | http://localhost:8501 |
| OGC API - Features | http://localhost:5000/collections |
| PostGIS | `localhost:5432` |

### Development

```bash
pytest -q                           # tests
ruff check .                        # lint
ruff format .                       # format
python -m sitetwin.etl districts    # run a single ingestion step
```

## How to use

1. Pick the **service radius** - how far a resident will walk (300, 500 or 800 m) - and,
   if you like, re-weight the five factors of the need index.
2. Shade the map by **need index** or **population**. At the **Districts** level each of
   the 24 districts shows its totals (residents, density, pharmacies, resident-weighted
   need); at the **Cells** level the map zooms in to individual cells and pharmacies.
   Pharmacies, recommendations and district outlines can be toggled in the sidebar.
3. The **recommended locations** are the five highest-scoring cells with commercial
   premises, at least 500 m apart. Each shows its index breakdown, how many residents it
   would newly serve and its expected Huff market share.
4. **Download as GeoPackage** to open the heatmap and the picks in QGIS or any GIS tool.
5. Open the **What-if scenario** tab to test a change before making it. Click a cell to
   add a simulated pharmacy, or click an existing one to remove it. The KPI cards compare
   the scenario with today: unserved residents, mean distance to the nearest pharmacy,
   residents per pharmacy and the market share the added pharmacies would win. The
   scenario lives only in your browser session.

### From code

```python
from sitetwin import recommend, score_location, simulate
from sitetwin.domain import Location, Scenario, Weights

result = recommend(radius_m=500, weights=Weights(), count=5)
result.top[0].score
# PointScore(location=Location(lat=42.784, lon=23.388), index=84.9,
#            contributions={"unserved": 39.4, "distance": 20.4, ...},
#            newly_served=2580.5, distance_m=4345.6, market_share_pct=100.0)

score_location(Location(42.6977, 23.3219), radius_m=500)

what_if = simulate(Scenario(added=[Location(42.6977, 23.3219)], removed=[12], radius_m=500))
what_if.baseline.unserved_residents, what_if.scenario.unserved_residents
```

## Model

| Part | Method |
|------|--------|
| Demand | Residents per building = residential floor area (floors x footprint; ground floor excluded for mixed use), scaled so each district matches the 2021 census. Cadastre buildings (2019) are completed with OpenStreetMap buildings it lacks. GHS-POP fills cells without building data and cross-checks the estimate. |
| Need index | I(x) = 100 (0.40 U + 0.25 D + 0.20 C + 0.10 T + 0.05 K): unserved residents in the radius, distance to the nearest pharmacy, Huff market share of a new pharmacy, transit stop within 300 m, commercial premises in the cell. U and D are percentile ranks over all of Sofia; C is min-max scaled. |
| Competition | Huff model P(i -> j) = d_ij^-2 / sum_k d_ik^-2 over pharmacies within 2 km. Market share = expected customers / residents within 2 km. |
| Recommendation | Highest-index cells with commercial premises, greedily spaced at least 500 m apart. |
| Validation | Leave-one-out: each existing pharmacy is removed and the index computed at its site. Removing one of a cluster leaves no gap, so the check covers isolated pharmacies (none other within the radius). |

## Data sources

| Source | Used for |
|--------|----------|
| [OpenStreetMap](https://www.openstreetmap.org/) via [OSMnx](https://osmnx.readthedocs.io/) and the [Geofabrik](https://download.geofabrik.de/europe/bulgaria.html) extract | Pharmacies, building outlines and buildings missing from the cadastre |
| [Sofiaplan](https://sofiaplan.bg/api/) | District boundaries; cadastre-derived building attributes (floors, units, use) |
| [NSI Census 2021](https://www.nsi.bg/) | Population per district, to calibrate demand |
| [GHS-POP](https://human-settlement.emergency.copernicus.eu/) | 100 m population grid, fallback and cross-check |
| [Sofia public transport GTFS](https://www.sofiatraffic.bg/bg/info-center/gtfs-danni) | Transit stops |

Map data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors (ODbL).

## Tech stack

- [Python 3.13](https://www.python.org/) with [NumPy](https://numpy.org/),
  [pandas](https://pandas.pydata.org/) and [SciPy](https://scipy.org/) - the model.
- [GeoPandas](https://geopandas.org/), [Shapely](https://shapely.readthedocs.io/),
  [OSMnx](https://osmnx.readthedocs.io/), [rasterio](https://rasterio.readthedocs.io/),
  [H3](https://h3geo.org/) - ingestion and the hexagonal grid.
- [PostgreSQL](https://www.postgresql.org/) + [PostGIS](https://postgis.net/) via
  [SQLAlchemy](https://www.sqlalchemy.org/) - spatial storage.
- [pygeoapi](https://pygeoapi.io/) - OGC API - Features.
- [Streamlit](https://streamlit.io/) + [pydeck](https://deckgl.readthedocs.io/) - the
  interactive interface.
- [Docker Compose](https://docs.docker.com/compose/) - the full stack.
- [GitHub Actions](https://github.com/features/actions) - CI, CodeQL, security scans,
  Dependabot.
- [pytest](https://docs.pytest.org/) and [Ruff](https://docs.astral.sh/ruff/) - tests,
  lint and format.
