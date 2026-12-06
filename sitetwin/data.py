import os
from dataclasses import dataclass
from typing import Protocol

import pandas as pd
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL

CELL_COLUMNS = [
    "h3_index",
    "district_id",
    "lat",
    "lon",
    "residents",
    "has_stop_300m",
    "has_commercial",
]
PHARMACY_COLUMNS = ["id", "name", "lat", "lon"]

CELLS_QUERY = text(
    """
    SELECT h3_index, district_id,
           ST_Y(ST_Centroid(geom)) AS lat, ST_X(ST_Centroid(geom)) AS lon,
           residents, has_stop_300m, has_commercial
    FROM cells
    ORDER BY h3_index
    """
)
PHARMACIES_QUERY = text(
    """
    SELECT id, name, ST_Y(geom) AS lat, ST_X(geom) AS lon
    FROM facilities
    WHERE category = :category
    ORDER BY id
    """
)


@dataclass
class TwinData:
    """Snapshot of the prepared tables the model works on."""

    cells: pd.DataFrame
    pharmacies: pd.DataFrame


class Repository(Protocol):
    def load(self) -> TwinData: ...


def database_url() -> URL:
    """URL of the twin's PostGIS database, read from the environment."""
    return URL.create(
        "postgresql+psycopg",
        username=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        host=os.environ.get("POSTGRES_HOST", "localhost"),
        port=int(os.environ.get("POSTGRES_PORT", "5432")),
        database=os.environ["POSTGRES_DB"],
    )


class PostgisRepository:
    """Reads the ``cells`` and ``facilities`` tables written by the ETL."""

    def __init__(self, engine: Engine | None = None) -> None:
        self.engine = engine or create_engine(database_url())

    def load(self) -> TwinData:
        with self.engine.connect() as conn:
            cells = pd.read_sql(CELLS_QUERY, conn)
            pharmacies = pd.read_sql(PHARMACIES_QUERY, conn, params={"category": "pharmacy"})
        return TwinData(cells=cells[CELL_COLUMNS], pharmacies=pharmacies[PHARMACY_COLUMNS])
