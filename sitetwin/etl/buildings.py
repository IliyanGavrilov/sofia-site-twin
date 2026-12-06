import geopandas as gpd
import pandas as pd
import shapely

from sitetwin import config
from sitetwin.etl import sources
from sitetwin.etl.geometry import area_m2

RESIDENTIAL = "residential"
MIXED = "mixed"
COMMERCIAL = "commercial"
OTHER = "other"
COMMERCIAL_USES = [MIXED, COMMERCIAL]

DEFAULT_FLOORS = 1

OSM_RESIDENTIAL = {
    "apartments",
    "residential",
    "house",
    "detached",
    "semidetached_house",
    "terrace",
    "dormitory",
    "bungalow",
}
OSM_COMMERCIAL = {"retail", "commercial", "office", "hotel", "supermarket", "kiosk"}
OSM_UNTYPED = "yes"
# Untyped OSM buildings smaller than this are taken to be garages and sheds, not homes.
MIN_UNTYPED_HOME_M2 = 60.0
# An OSM building this close to a cadastre building is the same building, not a newer one.
CADASTRE_MATCH_DISTANCE_M = 20.0

CADASTRE_COLUMNS = ["id_kk", "floorcount", "appcount", "buildingar", "Функц"]

USE_TYPE_BY_FUNCTION = {
    "Жилищна сграда - еднофамилна": RESIDENTIAL,
    "Жилищна сграда - многофамилна": RESIDENTIAL,
    "Друг вид сграда за обитаване": RESIDENTIAL,
    "Вилна сграда - еднофамилна": RESIDENTIAL,
    "Вилна сграда - многофамилна": RESIDENTIAL,
    "Общежитие": RESIDENTIAL,
    "Жилищна сграда със смесено предназначение": MIXED,
    "Сграда със смесено предназначение": MIXED,
    "Сграда за търговия": COMMERCIAL,
    "Административна, делова сграда": COMMERCIAL,
    "Сграда за обществено хранене": COMMERCIAL,
    "Сграда за битови услуги": COMMERCIAL,
    "Хотел": COMMERCIAL,
    "Апартаментен хотел": COMMERCIAL,
    "Курортна, туристическа сграда": COMMERCIAL,
}


def classify_use(function: pd.Series) -> pd.Series:
    """Map cadastre building functions to residential, mixed, commercial or other."""
    return function.map(USE_TYPE_BY_FUNCTION).fillna(OTHER)


def fill_floors(floors: pd.Series, district_id: pd.Series, use_type: pd.Series) -> pd.Series:
    """Replace missing or zero floor counts by the median of the same use type in the district."""
    known = floors.where(floors > 0)
    district_median = known.groupby([district_id, use_type]).transform("median")
    city_median = known.groupby(use_type).transform("median")
    return known.fillna(district_median).fillna(city_median).fillna(DEFAULT_FLOORS).round()


def read_cadastre() -> gpd.GeoDataFrame:
    """Cadastre-derived building centroids as points with the attributes the twin needs."""
    raw = gpd.read_file(
        sources.download(sources.BUILDING_ATTRS_URL, sources.BUILDING_ATTRS_FILE),
        columns=CADASTRE_COLUMNS,
    )
    return gpd.GeoDataFrame(
        {
            "source_ref": raw["id_kk"],
            "floors": raw["floorcount"],
            "units": raw["appcount"],
            "cadastre_area_m2": raw["buildingar"],
            "use_type": classify_use(raw["Функц"]),
        },
        geometry=shapely.get_geometry(raw.geometry.to_numpy(), 0),
        crs=raw.crs,
    )


def match_footprints(points: gpd.GeoDataFrame, footprints: gpd.GeoDataFrame) -> pd.DataFrame:
    """Smallest footprint containing each point: address and polygon, indexed like ``points``."""
    hits = gpd.sjoin(points[["geometry"]], footprints, predicate="within")
    smallest_first = hits.sort_values("area_m2")
    best = smallest_first[~smallest_first.index.duplicated()]
    return pd.DataFrame(
        {
            "address": best["address"],
            "footprint": footprints.geometry.loc[best["index_right"]].to_numpy(),
        },
        index=best.index,
    )


def footprint_area(cadastre_area_m2: pd.Series, geometry: gpd.GeoSeries) -> pd.Series:
    """Cadastre footprint area, falling back to the geometry's area where it is not positive."""
    return cadastre_area_m2.where(cadastre_area_m2 > 0, area_m2(geometry))


def with_footprints(points: gpd.GeoDataFrame, footprints: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Swap each point for its matching OSM footprint polygon and attach the OSM address."""
    matched = match_footprints(points, footprints)
    polygons = gpd.GeoSeries(matched["footprint"], crs=points.crs).reindex(points.index)
    geometry = polygons.fillna(points.geometry)
    return points.assign(address=matched["address"].reindex(points.index), geometry=geometry)


def classify_osm_use(building: pd.Series, area: pd.Series) -> pd.Series:
    """Use type from the OSM building tag; large untyped buildings count as homes."""
    housing = building.isin(OSM_RESIDENTIAL) | (
        (building == OSM_UNTYPED) & (area >= MIN_UNTYPED_HOME_M2)
    )
    use = pd.Series(OTHER, index=building.index).where(~housing, RESIDENTIAL)
    return use.where(~building.isin(OSM_COMMERCIAL), COMMERCIAL)


def osm_only(footprints: gpd.GeoDataFrame, cadastre: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """OSM buildings missing from the cadastre, e.g. built after it, shaped like cadastre rows."""
    metric_points = cadastre[["geometry"]].to_crs(config.METRIC_SRID)
    near = footprints.to_crs(config.METRIC_SRID).sjoin_nearest(
        metric_points, max_distance=CADASTRE_MATCH_DISTANCE_M
    )
    extra = footprints.drop(index=near.index.unique())
    return gpd.GeoDataFrame(
        {
            "source_ref": extra["source_ref"],
            "floors": extra["levels"],
            "units": pd.Series(pd.NA, index=extra.index, dtype="Int64"),
            "cadastre_area_m2": float("nan"),
            "use_type": classify_osm_use(extra["building"], extra["area_m2"]),
            "address": extra["address"],
        },
        geometry=extra.geometry,
        crs=footprints.crs,
    )
