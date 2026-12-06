import logging

from sqlalchemy import Connection, Engine, text

from sitetwin import config

log = logging.getLogger(__name__)

NEAREST_PHARMACY = text(
    """
    UPDATE cells SET dist_nearest_m = nearest.distance_m
    FROM (
        SELECT c.h3_index, near.distance_m
        FROM cells c
        LEFT JOIN LATERAL (
            SELECT ST_Distance(
                       CAST(ST_Centroid(c.geom) AS geography), CAST(f.geom AS geography)
                   ) AS distance_m
            FROM facilities f
            WHERE f.category = 'pharmacy'
            ORDER BY ST_Centroid(c.geom) <-> f.geom
            LIMIT 1
        ) near ON true
    ) nearest
    WHERE cells.h3_index = nearest.h3_index
    """
)
STOP_NEARBY = text(
    """
    UPDATE cells SET has_stop_300m = EXISTS (
        SELECT 1 FROM facilities f
        WHERE f.category = 'transit_stop'
          AND ST_DWithin(
                  CAST(ST_Centroid(cells.geom) AS geography), CAST(f.geom AS geography), :radius_m
              )
    )
    """
)
FACILITY_CELL = text(
    """
    UPDATE facilities f SET h3_index = (
        SELECT c.h3_index FROM cells c WHERE ST_Intersects(c.geom, f.geom)
        ORDER BY c.h3_index LIMIT 1
    )
    """
)


def update_metrics(conn: Connection) -> None:
    """Refresh pharmacy distance, transit-stop flag and facility cells from current facilities."""
    conn.execute(FACILITY_CELL)
    conn.execute(NEAREST_PHARMACY)
    conn.execute(STOP_NEARBY, {"radius_m": config.STOP_RADIUS_M})


def run(engine: Engine) -> None:
    """Compute the facility-dependent cell metrics."""
    with engine.begin() as conn:
        update_metrics(conn)
    log.info("cell metrics updated")
