import logging

import geopandas as gpd
import pandas as pd
from sqlalchemy import Connection, Engine, text

from sitetwin.etl import buildings as bld
from sitetwin.etl import db, districts, footprints, sources
from sitetwin.etl.cells import aggregate_cells, build_cells, districts_of_cells, h3_indices
from sitetwin.etl.geometry import centroids
from sitetwin.etl.ghs import read_ghs_cells
from sitetwin.etl.nsi import nsi_districts
from sitetwin.etl.population import allocate_residents, ghs_correlation

log = logging.getLogger(__name__)

CLEAR_FACILITY_CELLS = text("UPDATE facilities SET h3_index = NULL")
CLEAR_BUILDINGS = text("DELETE FROM buildings")
CLEAR_CELLS = text("DELETE FROM cells")
INSERT_CHUNK_ROWS = 10_000
BUILDING_COLUMNS = [
    "h3_index",
    "dataset_id",
    "source_ref",
    "geom",
    "floors",
    "footprint_m2",
    "use_type",
    "units",
    "residents_est",
    "address",
]


CADASTRE = "cadastre"
OSM = "osm"


def with_district(buildings: gpd.GeoDataFrame, polygons: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Attach the district holding each building's centroid; buildings outside are dropped."""
    areas = polygons[["id", "geometry"]].rename(columns={"id": "district_id"})
    centres = gpd.GeoDataFrame(geometry=centroids(buildings.geometry), crs=buildings.crs)
    hits = gpd.sjoin(centres, areas, predicate="within")
    district = hits.loc[~hits.index.duplicated(), "district_id"]
    return buildings.loc[district.index].assign(district_id=district)


def prepare_buildings(
    points: gpd.GeoDataFrame, footprint_polygons: gpd.GeoDataFrame, areas: gpd.GeoDataFrame
) -> gpd.GeoDataFrame:
    """Cadastre buildings plus newer OSM-only ones, with filled floors, area and H3 cell."""
    cadastre = bld.with_footprints(points, footprint_polygons).assign(source=CADASTRE)
    newer = with_district(bld.osm_only(footprint_polygons, points), areas).assign(source=OSM)
    log.info("%d OSM buildings are missing from the cadastre", len(newer))
    matched = pd.concat([cadastre, newer], ignore_index=True)
    centre = centroids(matched.geometry)
    return matched.assign(
        floors=bld.fill_floors(
            matched["floors"], matched["district_id"], matched["use_type"]
        ).astype(int),
        footprint_m2=bld.footprint_area(matched["cadastre_area_m2"], matched.geometry),
        h3_index=h3_indices(centre.x.to_numpy(), centre.y.to_numpy()),
    ).drop(columns="cadastre_area_m2")


def insert(conn: Connection, frame: gpd.GeoDataFrame, table: str) -> None:
    """Append a frame to an existing table."""
    frame.to_postgis(table, conn, if_exists="append", index=False, chunksize=INSERT_CHUNK_ROWS)


def store_demand(
    conn: Connection,
    cells: gpd.GeoDataFrame,
    prepared: gpd.GeoDataFrame,
    dataset_ids: dict[str, int],
) -> None:
    """Replace cells and buildings in one transaction."""
    conn.execute(CLEAR_FACILITY_CELLS)
    conn.execute(CLEAR_BUILDINGS)
    conn.execute(CLEAR_CELLS)
    insert(conn, cells, "cells")
    stored = prepared.assign(
        dataset_id=prepared["source"].map(dataset_ids),
        h3_index=prepared["h3_index"].where(prepared["h3_index"].isin(cells["h3_index"])),
    ).rename_geometry("geom")
    insert(conn, stored[BUILDING_COLUMNS], "buildings")


def run(engine: Engine) -> None:
    """Build buildings, resident estimates and H3 cells, then load them."""
    with engine.connect() as conn:
        areas = districts.read_districts(conn)
    points = with_district(bld.read_cadastre(), areas)
    log.info("%d cadastre buildings inside the districts", len(points))
    prepared = prepare_buildings(points, footprints.read_footprints(areas), areas)
    log.info("%d buildings have an OSM footprint", (prepared.geom_type == "Polygon").sum())

    ghs = read_ghs_cells()
    ghs["district_id"] = districts_of_cells(pd.Index(ghs["h3_index"]), areas).to_numpy()
    ghs = ghs.dropna(subset=["district_id"])
    totals = nsi_districts().set_index("id")["population"]
    allocation = allocate_residents(prepared, ghs, totals)
    prepared["residents_est"] = allocation.buildings
    fallback = allocation.fallback_cells
    log.info("%d GHS-only cells carry %.0f residents", len(fallback), fallback["residents"].sum())

    by_cell = prepared.groupby("h3_index")["residents_est"].sum()
    log.info(
        "GHS correlation (building-based vs GHS per cell): %.3f", ghs_correlation(by_cell, ghs)
    )

    cells = build_cells(aggregate_cells(prepared, fallback), areas)
    with engine.begin() as conn:
        dataset_ids = {
            CADASTRE: db.register_dataset(
                conn,
                sources.BUILDING_ATTRS_DATASET,
                sources.BUILDING_ATTRS_URL,
                sources.SOFIAPLAN_LICENSE,
            ),
            OSM: db.register_dataset(
                conn,
                sources.OSM_FOOTPRINTS_DATASET,
                sources.OSM_EXTRACT_URL,
                sources.OSM_LICENSE,
            ),
        }
        db.register_dataset(conn, sources.GHS_DATASET, sources.GHS_URL, sources.GHS_LICENSE)
        store_demand(conn, cells, prepared, dataset_ids)
    log.info("stored %d cells and %d buildings", len(cells), len(prepared))
